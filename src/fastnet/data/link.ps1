# FastNet / NetBoost - faits sur le lien physique (lecture seule).
# Source unique partagee par le paquet Python et par server.ps1.
# Aucun accent dans ce fichier. Aucune adresse IP publique ni MAC en sortie.
param([switch]$Emit, [int]$Days = 30)

function Get-LinkMaxSpeed($p) {
    # Vitesses proposees par le pilote (propriete normalisee *SpeedDuplex).
    if ($null -eq $p) { return $null }
    $max = 0
    foreach ($texte in @($p.ValidDisplayValues)) {
        if ([string]$texte -match '(\d+(?:[.,]\d+)?)\s*(G|M)') {
            $v = [double]($matches[1].Replace(',', '.'))
            if ($matches[2] -ceq 'G') { $v = $v * 1000 }
            if ($v -gt $max) { $max = $v }
        }
    }
    # 6 = 1 Gb/s duplex integral dans la norme NDIS.
    if ($max -lt 1000 -and (@($p.ValidRegistryValues) -contains '6')) { $max = 1000 }
    if ($max -gt 0) { return [int]$max }
    return $null
}

function Get-LinkProperty($props, [string[]]$mots) {
    foreach ($mot in $mots) {
        $p = @($props | Where-Object { $_.RegistryKeyword -eq $mot })
        if ($p.Count -gt 0 -and $null -ne $p[0].RegistryValue) { return [int](@($p[0].RegistryValue)[0]) }
    }
    return $null
}

function Get-LinkDefaultRoute {
    # Apres une coupure, Windows garde la route DHCP de la carte debranchee :
    # seules les cartes reellement connectees comptent.
    $actives = @(Get-NetIPInterface -AddressFamily IPv4 -ConnectionState Connected -ErrorAction SilentlyContinue | ForEach-Object { [int]$_.InterfaceIndex })
    return (Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |
        Where-Object { $actives -contains [int]$_.InterfaceIndex } |
        Sort-Object { [int]$_.RouteMetric + [int]$_.InterfaceMetric } | Select-Object -First 1)
}

function Get-LinkHistory($ad, [int]$jours) {
    # Le journal Systeme du pilote (fournisseur = nom du service) donne les
    # coupures et la vitesse negociee a chaque retour du lien.
    $cle = 'HKLM:\SYSTEM\CurrentControlSet\Enum\' + $ad.PnPDeviceID
    $service = [string](Get-ItemProperty -LiteralPath $cle -Name Service -ErrorAction SilentlyContinue).Service
    if ([string]::IsNullOrEmpty($service)) { return $null }
    $maintenant = Get-Date
    try {
        $evts = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = $service; StartTime = $maintenant.AddDays(-$jours) } -ErrorAction Stop)
    }
    catch {
        return $null
    }
    $h = [ordered]@{ days = $jours; down = 0; down_24h = 0; up = 0; half_duplex = 0; best_mbps = $null; last_down = $null; resets = 0 }
    foreach ($e in $evts) {
        $m = [string]$e.Message
        if ($m -notlike ('*' + $ad.InterfaceDescription + '*')) { continue }
        if ($m -match 'disconnected|link is down') {
            $h.down++
            if ($e.TimeCreated -gt $maintenant.AddHours(-24)) { $h.down_24h++ }
            if ($null -eq $h.last_down) { $h.last_down = $e.TimeCreated.ToString('s') }
        }
        elseif ($m -match '(\d+(?:\.\d+)?)\s*(G|M)bps') {
            $h.up++
            $v = [double]$matches[1]
            if ($matches[2] -eq 'G') { $v = $v * 1000 }
            if ($null -eq $h.best_mbps -or $v -gt $h.best_mbps) { $h.best_mbps = [int]$v }
            if ($m -match 'half') { $h.half_duplex++ }
        }
    }
    if (($h.down + $h.up) -eq 0) { return $null }
    $ndis = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-NDIS'; Id = 10400; StartTime = $maintenant.AddDays(-$jours) } -ErrorAction SilentlyContinue)
    $h.resets = @($ndis | Where-Object { [string]$_.Message -like ('*' + $ad.InterfaceDescription + '*') }).Count
    return $h
}

function Get-LinkWifi {
    $out = (& netsh wlan show interfaces | Out-String)
    if ($LASTEXITCODE -ne 0) { return $null }
    $w = [ordered]@{ signal_pct = $null; band_ghz = $null; channel = $null }
    if ($out -match 'Signal\s*:\s*(\d+)\s*%') { $w.signal_pct = [int]$matches[1] }
    if ($out -match '(?:Band|Bande)\s*:\s*(\d)(?:[.,]\d)?\s*GHz') { $w.band_ghz = [int]$matches[1] }
    if ($out -match '(?:Channel|Canal)\s*:\s*(\d+)') { $w.channel = [int]$matches[1] }
    if ($null -eq $w.band_ghz -and $null -ne $w.channel) { $w.band_ghz = $(if ($w.channel -le 14) { 2 } else { 5 }) }
    return $w
}

function Get-LinkFacts([int]$Jours = 30) {
    $route = @(Get-LinkDefaultRoute)
    $liste = New-Object System.Collections.ArrayList
    foreach ($ad in @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue)) {
        $media = [string]$ad.PhysicalMediaType
        $type = 'other'
        if ($media -match '802\.11') { $type = 'wifi' }
        elseif ($media -match '802\.3' -and [string]$ad.PnPDeviceID -notlike 'BTH*') { $type = 'ethernet' }
        if ($type -eq 'other') { continue }
        $actif = ([string]$ad.Status -eq 'Up')
        $vitesse = $null
        if ($actif) { $vitesse = [math]::Round([double]$ad.ReceiveLinkSpeed / 1000000, 1) }
        $ips = @(Get-NetIPAddress -InterfaceIndex $ad.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | ForEach-Object { [string]$_.IPAddress })
        $ip = 'none'
        if (-not $actif) { $ips = @() }
        if (@($ips | Where-Object { $_ -notlike '169.254.*' }).Count -gt 0) { $ip = 'ok' }
        elseif ($ips.Count -gt 0) { $ip = 'apipa' }
        $stats = Get-NetAdapterStatistics -Name $ad.Name -ErrorAction SilentlyContinue
        $erreurs = $null
        if ($null -ne $stats) { $erreurs = [int64]$stats.ReceivedPacketErrors + [int64]$stats.OutboundPacketErrors }
        $f = [ordered]@{
            name          = [string]$ad.Name
            description   = [string]$ad.InterfaceDescription
            kind          = $type
            enabled       = ([string]$ad.AdminStatus -eq 'Up')
            up            = $actif
            speed_mbps    = $vitesse
            max_mbps      = $null
            duplex        = $null
            autoneg       = $null
            eee           = $null
            ip            = $ip
            default_route = ($route.Count -gt 0 -and [int]$route[0].InterfaceIndex -eq [int]$ad.ifIndex)
            errors        = $erreurs
            history       = $null
            wifi          = $null
        }
        if ($type -eq 'ethernet') {
            $props = @(Get-NetAdapterAdvancedProperty -Name $ad.Name -ErrorAction SilentlyContinue)
            $f.max_mbps = Get-LinkMaxSpeed ($props | Where-Object { $_.RegistryKeyword -eq '*SpeedDuplex' } | Select-Object -First 1)
            if ($actif) { $f.duplex = $(if ($ad.FullDuplex) { 'full' } else { 'half' }) }
            $sd = Get-LinkProperty $props @('*SpeedDuplex')
            if ($null -ne $sd) { $f.autoneg = ($sd -eq 0) }
            $eee = Get-LinkProperty $props @('*EEE', 'EEELinkAdvertisement')
            if ($null -ne $eee) { $f.eee = ($eee -ne 0) }
            $f.history = Get-LinkHistory $ad $Jours
        }
        elseif ($actif) { $f.wifi = Get-LinkWifi }
        [void]$liste.Add($f)
    }
    $passerelle = $null
    $dns = @()
    if ($route.Count -gt 0) {
        $passerelle = [string]$route[0].NextHop
        if ($passerelle -eq '0.0.0.0') { $passerelle = $null }
        $ni = [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object {
            $v4 = $null
            try { $v4 = $_.GetIPProperties().GetIPv4Properties() } catch { $v4 = $null }
            $null -ne $v4 -and $v4.Index -eq [int]$route[0].InterfaceIndex
        } | Select-Object -First 1
        if ($null -ne $ni) {
            $dns = @($ni.GetIPProperties().DnsAddresses | Where-Object { [string]$_.AddressFamily -eq 'InterNetwork' } | ForEach-Object { [string]$_ })
        }
    }
    return [ordered]@{ adapters = $liste.ToArray(); gateway = $passerelle; dns = $dns }
}

if ($Emit) {
    $ErrorActionPreference = 'Stop'
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    ConvertTo-Json -InputObject (Get-LinkFacts $Days) -Depth 6 -Compress
}
