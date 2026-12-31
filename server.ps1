# NetBoost - serveur local (PowerShell 5.1)
# Aucun accent dans ce fichier.
param([switch]$NoBrowser, [switch]$PauseOnError)
$ErrorActionPreference = 'Stop'

trap {
    Write-Host ('ERREUR : ' + $_.Exception.Message) -ForegroundColor Red
    if ($PauseOnError) { $null = Read-Host 'Appuyez sur Entree pour fermer' }
    exit 1
}

# Faits sur le lien physique : meme source que le paquet Python.
$LinkPath = Join-Path $PSScriptRoot 'src\fastnet\data\link.ps1'
if (-not (Test-Path -LiteralPath $LinkPath)) { throw 'link.ps1 introuvable : gardez le dossier FastNet complet.' }
. $LinkPath

$HtmlPath    = Join-Path $PSScriptRoot 'index.html'
$BackupPath  = Join-Path $PSScriptRoot 'backup.json'
$Utf8        = New-Object System.Text.UTF8Encoding($false)
$WifiSub     = '19cbb8fa-5279-450e-9fac-8a3d5fedd0c1'
$WifiSetting = '12bbebe6-58d6-4636-95bb-3217ef867c1a'
$DoKey       = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization'
$Domains     = @('google.com', 'wikipedia.org', 'facebook.com', 'youtube.com', 'microsoft.com')
$Token       = [guid]::NewGuid().ToString('N')
$script:Running = $true

# ---------- Outils ----------

function Write-Log([string]$msg) {
    Write-Host ('[' + (Get-Date -Format 'HH:mm:ss') + '] ' + $msg)
}

function Assert-Exit([string]$quoi) {
    if ($LASTEXITCODE -ne 0) { throw ($quoi + ' a echoue (code ' + $LASTEXITCODE + ').') }
}

function Get-DecFromHex([string]$hex) {
    return [int64][Convert]::ToInt64($hex.Substring(2), 16)
}

function Format-DnsList([string]$texte) {
    $parts = @($texte -split '[,; ]+' | Where-Object { $_ -ne '' })
    return ($parts -join ',')
}

function Send-Json($ctx, [bool]$ok, $data, [int]$status = 200, [string]$err = '') {
    if ($ok) {
        $obj = [ordered]@{ ok = $true; data = $data }
    }
    else {
        $obj = [ordered]@{ ok = $false; error = $err }
    }
    $json = $obj | ConvertTo-Json -Depth 8 -Compress
    $bytes = [Text.Encoding]::UTF8.GetBytes($json)
    $ctx.Response.StatusCode = $status
    $ctx.Response.ContentType = 'application/json; charset=utf-8'
    $ctx.Response.ContentLength64 = $bytes.Length
    $ctx.Response.OutputStream.Write($bytes, 0, $bytes.Length)
}

# ---------- Carte reseau active ----------

function Get-ActiveRoute {
    $route = Get-LinkDefaultRoute
    if ($null -eq $route) { throw 'Aucune carte connectee a Internet. Verifiez le cable Ethernet ou le Wi-Fi.' }
    return $route
}

function Get-ActiveInfo {
    $route = Get-ActiveRoute
    $ad = Get-NetAdapter -InterfaceIndex ([int]$route.InterfaceIndex)
    $guidSimple = ([string]$ad.InterfaceGuid).Trim('{}')
    $media = [string]$ad.PhysicalMediaType
    $type = $media
    if ($media -match '802\.11') { $type = 'Wi-Fi' } elseif ($media -match '802\.3') { $type = 'Ethernet' }
    $gw = [string]$route.NextHop
    if ([string]::IsNullOrEmpty($gw) -or $gw -eq '0.0.0.0') { $gw = $null }
    return [pscustomobject]@{
        Index   = [int]$route.InterfaceIndex
        Guid    = ('{' + $guidSimple + '}')
        Name    = [string]$ad.Name
        Type    = $type
        Speed   = [string]$ad.LinkSpeed
        Gateway = $gw
    }
}

function Get-CurrentDns([int]$index) {
    $d = Get-DnsClientServerAddress -InterfaceIndex $index -AddressFamily IPv4 -ErrorAction Stop
    return @($d.ServerAddresses | Where-Object { $_ })
}

function Get-WifiSignal {
    $out = (& netsh wlan show interfaces | Out-String)
    if ($LASTEXITCODE -ne 0) { return $null }
    if ($out -match 'Signal\s*:\s*(\d+)%') { return [int]$matches[1] }
    return $null
}

# ---------- Wi-Fi (economie d'energie) ----------

function Get-WifiPower {
    $out = (& powercfg /query SCHEME_CURRENT $WifiSub $WifiSetting | Out-String)
    Assert-Exit 'powercfg /query'
    $valeurs = [regex]::Matches($out, '0x[0-9a-fA-F]{8}')
    if ($valeurs.Count -lt 2) { throw 'Valeurs Wi-Fi introuvables dans la sortie de powercfg.' }
    return [pscustomobject]@{
        AC = $valeurs[$valeurs.Count - 2].Value
        DC = $valeurs[$valeurs.Count - 1].Value
    }
}

function Set-WifiPower([string]$ac, [string]$dc) {
    & powercfg /setacvalueindex SCHEME_CURRENT $WifiSub $WifiSetting $ac | Out-Null
    Assert-Exit 'powercfg /setacvalueindex'
    & powercfg /setdcvalueindex SCHEME_CURRENT $WifiSub $WifiSetting $dc | Out-Null
    Assert-Exit 'powercfg /setdcvalueindex'
    & powercfg /setactive SCHEME_CURRENT | Out-Null
    Assert-Exit 'powercfg /setactive'
}

# ---------- Ethernet ----------

function Get-EthernetAdapter {
    $liste = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object {
        [string]$_.PhysicalMediaType -match '802\.3' -and [string]$_.PnPDeviceID -notlike 'BTH*' })
    $actives = @($liste | Where-Object { [string]$_.Status -eq 'Up' })
    if ($actives.Count -gt 0) { return $actives[0] }
    if ($liste.Count -gt 0) { return $liste[0] }
    return $null
}

function Get-EeeProperty([string]$nom) {
    return (Get-NetAdapterAdvancedProperty -Name $nom -ErrorAction SilentlyContinue |
        Where-Object { @('*EEE', 'EEELinkAdvertisement') -contains $_.RegistryKeyword } | Select-Object -First 1)
}

function Set-EeeValue([string]$nom, [string]$mot, [string]$valeur) {
    Set-NetAdapterAdvancedProperty -Name $nom -RegistryKeyword $mot -RegistryValue $valeur
    return [string](@((Get-EeeProperty $nom).RegistryValue)[0])
}

function Get-EthernetData {
    $faits = Get-LinkFacts 30
    return [ordered]@{ adapters = @($faits.adapters | Where-Object { $_.kind -eq 'ethernet' }) }
}

function Get-LiveData {
    # Appel leger, repete chaque seconde pendant le suivi du cable.
    $ad = Get-EthernetAdapter
    if ($null -eq $ad) { throw 'Aucune carte Ethernet detectee.' }
    $actif = ([string]$ad.Status -eq 'Up')
    return [ordered]@{
        up         = $actif
        speed_mbps = $(if ($actif) { [math]::Round([double]$ad.ReceiveLinkSpeed / 1000000, 1) } else { $null })
        duplex     = $(if (-not $actif) { $null } elseif ($ad.FullDuplex) { 'full' } else { 'half' })
    }
}

function Invoke-EeeOff {
    $ad = Get-EthernetAdapter
    if ($null -eq $ad) { throw 'Aucune carte Ethernet detectee.' }
    $p = Get-EeeProperty $ad.Name
    if ($null -eq $p) { throw 'Cette carte ne propose pas le reglage EEE.' }
    $b = Initialize-Backup
    if ($null -eq $b.PSObject.Properties['Eee']) {
        # Sauvegarde plus ancienne que ce reglage : on la complete sans rien ecraser.
        $origine = [pscustomobject]@{ Name = [string]$ad.Name; Keyword = [string]$p.RegistryKeyword; Value = [string](@($p.RegistryValue)[0]) }
        $b | Add-Member -NotePropertyName Eee -NotePropertyValue $origine
        [IO.File]::WriteAllText($BackupPath, ($b | ConvertTo-Json -Depth 4), $Utf8)
    }
    $relu = Set-EeeValue $ad.Name $p.RegistryKeyword '0'
    return [ordered]@{ value = $relu; disabled = ($relu -eq '0') }
}

# ---------- Sauvegarde ----------

function Get-DnsManual([string]$guidAccolades) {
    $key = 'HKLM:\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\' + $guidAccolades
    $item = Get-ItemProperty -LiteralPath $key -Name NameServer -ErrorAction SilentlyContinue
    if ($null -eq $item -or $null -eq $item.NameServer) { return '' }
    return [string]$item.NameServer
}

function Read-Backup {
    $raw = [IO.File]::ReadAllText($BackupPath, [Text.Encoding]::UTF8)
    return ($raw | ConvertFrom-Json)
}

function Initialize-Backup {
    # Ne jamais ecraser un backup.json existant
    if (Test-Path -LiteralPath $BackupPath) { return (Read-Backup) }

    $info = Get-ActiveInfo
    $dnsManual = Get-DnsManual $info.Guid
    $tcp = [string](Get-NetTCPSetting -SettingName Internet -ErrorAction Stop).AutoTuningLevelLocal

    $wifiAC = $null
    $wifiDC = $null
    try {
        $w = Get-WifiPower
        $wifiAC = $w.AC
        $wifiDC = $w.DC
    }
    catch {
        Write-Log ('Lecture Wi-Fi impossible : ' + $_.Exception.Message)
    }

    $dod = $null
    $dk = Get-ItemProperty -LiteralPath $DoKey -Name DODownloadMode -ErrorAction SilentlyContinue
    if ($null -ne $dk -and $null -ne $dk.DODownloadMode) { $dod = [int]$dk.DODownloadMode }

    $obj = [ordered]@{
        CreatedAt            = (Get-Date).ToString('s')
        InterfaceGuid        = $info.Guid
        InterfaceIndex       = $info.Index
        DnsManual            = $dnsManual
        AutoTuningLevelLocal = $tcp
        WifiPowerAC          = $wifiAC
        WifiPowerDC          = $wifiDC
        DODownloadMode       = $dod
    }
    $json = $obj | ConvertTo-Json -Depth 4
    [IO.File]::WriteAllText($BackupPath, $json, $Utf8)
    Write-Log 'backup.json cree.'
    return (Read-Backup)
}

# ---------- Mesures ----------

function Test-Host([string]$nom, [string]$ip, [int]$echos = 20, [int]$chauffe = 2) {
    $p = New-Object System.Net.NetworkInformation.Ping
    $temps = New-Object System.Collections.ArrayList
    $perdus = 0
    $envoyes = 0
    # Echauffement : 2 echos non comptes (resolution ARP, reveil radio).
    for ($i = 0; $i -lt $chauffe; $i++) { try { $null = $p.Send($ip, 1000) } catch { } }
    for ($i = 0; $i -lt $echos; $i++) {
        # Cible muette : inutile d'attendre 20 delais.
        if ($envoyes -ge 4 -and $temps.Count -eq 0) { break }
        $envoyes++
        try {
            $r = $p.Send($ip, 1000)
            if ($r.Status -eq [System.Net.NetworkInformation.IPStatus]::Success) {
                [void]$temps.Add([double]$r.RoundtripTime)
            }
            else {
                $perdus++
            }
        }
        catch {
            $perdus++
        }
    }
    $p.Dispose()

    $avg = $null
    $jit = $null
    if ($temps.Count -gt 0) {
        $avg = [math]::Round((($temps | Measure-Object -Average).Average), 1)
    }
    if ($temps.Count -ge 2) {
        $ecarts = @()
        for ($i = 1; $i -lt $temps.Count; $i++) {
            $ecarts += [math]::Abs($temps[$i] - $temps[$i - 1])
        }
        $jit = [math]::Round((($ecarts | Measure-Object -Average).Average), 1)
    }
    return [ordered]@{
        name   = $nom
        ip     = $ip
        avg    = $avg
        jitter = $jit
        loss   = [math]::Round($perdus * 100.0 / $envoyes, 1)
    }
}

function Test-DnsServer([string]$cle, [string]$nom, [string]$ip) {
    $temps = New-Object System.Collections.ArrayList
    $echecs = 0
    foreach ($d in $Domains) {
        try {
            $sw = [Diagnostics.Stopwatch]::StartNew()
            $null = Resolve-DnsName -Name $d -Server $ip -Type A -DnsOnly -ErrorAction Stop
            $sw.Stop()
            [void]$temps.Add($sw.Elapsed.TotalMilliseconds)
        }
        catch {
            $echecs++
        }
    }
    $med = $null
    if ($temps.Count -gt 0) {
        $s = @($temps | Sort-Object)
        $n = $s.Count
        $mid = [int][math]::Floor($n / 2)
        if ($n % 2 -eq 1) { $med = $s[$mid] } else { $med = ($s[$mid - 1] + $s[$mid]) / 2 }
        $med = [math]::Round($med, 1)
    }
    return [ordered]@{
        key      = $cle
        name     = $nom
        ip       = $ip
        median   = $med
        failures = $echecs
    }
}

# ---------- Donnees de lecture ----------

function Get-StatusData {
    $info = Get-ActiveInfo
    $dns = @(Get-CurrentDns $info.Index)
    $signal = $null
    try { $signal = Get-WifiSignal } catch { $signal = $null }
    $tcp = $null
    try { $tcp = [string](Get-NetTCPSetting -SettingName Internet).AutoTuningLevelLocal } catch { $tcp = $null }
    $wAC = $null
    $wDC = $null
    try {
        $w = Get-WifiPower
        $wAC = $w.AC
        $wDC = $w.DC
    }
    catch { $wAC = $null; $wDC = $null }
    $dod = $null
    $dk = Get-ItemProperty -LiteralPath $DoKey -Name DODownloadMode -ErrorAction SilentlyContinue
    if ($null -ne $dk -and $null -ne $dk.DODownloadMode) { $dod = [int]$dk.DODownloadMode }
    return [ordered]@{
        name     = $info.Name
        type     = $info.Type
        linkSpeed = $info.Speed
        box      = $info.Gateway
        dns      = $dns
        signal   = $signal
        reglages = [ordered]@{ tcp = $tcp; wifiAC = $wAC; wifiDC = $wDC; dodm = $dod }
    }
}

function Get-PingData {
    $info = Get-ActiveInfo
    $box = $null
    if ($info.Gateway) { $box = Test-Host 'Box' $info.Gateway }
    $inet = New-Object System.Collections.ArrayList
    [void]$inet.Add((Test-Host 'Internet 1.1.1.1' '1.1.1.1'))
    [void]$inet.Add((Test-Host 'Internet 8.8.8.8' '8.8.8.8'))
    return [ordered]@{ box = $box; internet = $inet.ToArray() }
}

function Get-DnsTestData {
    $info = Get-ActiveInfo
    $cur = @(Get-CurrentDns $info.Index)
    $res = New-Object System.Collections.ArrayList
    if ($cur.Count -gt 0) { [void]$res.Add((Test-DnsServer 'actuel' ('Actuel (' + $cur[0] + ')') $cur[0])) }
    [void]$res.Add((Test-DnsServer 'cloudflare' 'Cloudflare' '1.1.1.1'))
    [void]$res.Add((Test-DnsServer 'google' 'Google' '8.8.8.8'))
    [void]$res.Add((Test-DnsServer 'quad9' 'Quad9' '9.9.9.9'))
    return ,$res.ToArray()
}

# Mesure une adresse DNS saisie sans modifier aucun reglage.
function Test-CustomDns([string]$texte) {
    $ip = Get-ValidDnsAddress $texte
    return Test-DnsServer 'perso' ('Personnalise (' + $ip + ')') $ip
}

function Get-AppsData {
    $conns = @(Get-NetTCPConnection -State Established -ErrorAction SilentlyContinue)
    $groupes = @($conns | Group-Object -Property OwningProcess | Sort-Object -Property Count -Descending | Select-Object -First 10)
    $apps = New-Object System.Collections.ArrayList
    foreach ($g in $groupes) {
        $procId = [int]$g.Name
        $pname = 'Inconnu'
        if ($procId -eq 0) {
            $pname = 'Systeme (inactif)'
        }
        else {
            try { $pname = [string](Get-Process -Id $procId -ErrorAction Stop).ProcessName } catch { $pname = 'Inconnu' }
        }
        [void]$apps.Add([ordered]@{ process = $pname; pid = $procId; count = [int]$g.Count })
    }
    return ,$apps.ToArray()
}

# ---------- Actions d'ecriture ----------

# Adresse IPv4 choisie par l'utilisateur. Refus strict : ni forme abregee (1.1),
# ni zeros de tete (010.1.1.1), ni 0.0.0.0, diffusion ou multidiffusion.
function Get-ValidDnsAddress([string]$texte) {
    $t = $texte.Trim()
    $oct = '(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'
    if ($t -notmatch ('^' + $oct + '(\.' + $oct + '){3}$')) {
        throw 'Adresse DNS invalide. Indiquez une adresse IPv4 comme 9.9.9.9.'
    }
    $premier = [int]$t.Split('.')[0]
    if ($t -eq '0.0.0.0' -or $t -eq '255.255.255.255' -or ($premier -ge 224 -and $premier -le 239)) {
        throw 'Adresse DNS invalide : ni 0.0.0.0, ni diffusion, ni multidiffusion.'
    }
    return $t
}

function Set-DnsChoice([string]$choix, [string]$principal = '', [string]$secondaire = '') {
    Initialize-Backup | Out-Null
    $info = Get-ActiveInfo
    switch ($choix) {
        'cloudflare' { Set-DnsClientServerAddress -InterfaceIndex $info.Index -ServerAddresses @('1.1.1.1', '1.0.0.1') }
        'google'     { Set-DnsClientServerAddress -InterfaceIndex $info.Index -ServerAddresses @('8.8.8.8', '8.8.4.4') }
        'quad9'      { Set-DnsClientServerAddress -InterfaceIndex $info.Index -ServerAddresses @('9.9.9.9', '149.112.112.112') }
        'auto'       { Set-DnsClientServerAddress -InterfaceIndex $info.Index -ResetServerAddresses }
        'perso'      {
            $liste = @(Get-ValidDnsAddress $principal)
            if ($secondaire.Trim() -ne '') {
                $deux = Get-ValidDnsAddress $secondaire
                if ($deux -ne $liste[0]) { $liste += $deux }
            }
            Set-DnsClientServerAddress -InterfaceIndex $info.Index -ServerAddresses $liste
        }
        default      { throw 'Choix DNS inconnu.' }
    }
    Clear-DnsClientCache
    return [ordered]@{ dns = @(Get-CurrentDns $info.Index) }
}

function Invoke-FlushDns {
    Initialize-Backup | Out-Null
    Clear-DnsClientCache
    $n = @(Get-DnsClientCache -ErrorAction SilentlyContinue).Count
    return [ordered]@{ cacheEntries = $n }
}

function Invoke-TcpNormal {
    Initialize-Backup | Out-Null
    & netsh int tcp set global autotuninglevel=normal | Out-Null
    Assert-Exit 'netsh autotuninglevel'
    $v = [string](Get-NetTCPSetting -SettingName Internet).AutoTuningLevelLocal
    return [ordered]@{ autotuning = $v }
}

function Invoke-WifiMax {
    $b = Initialize-Backup
    if ($null -eq $b.WifiPowerAC -or $null -eq $b.WifiPowerDC) {
        throw "Valeur d'origine Wi-Fi inconnue : modification refusee, pour pouvoir la restaurer."
    }
    Set-WifiPower '0' '0'
    $w = Get-WifiPower
    $maxi = ((Get-DecFromHex $w.AC) -eq 0 -and (Get-DecFromHex $w.DC) -eq 0)
    return [ordered]@{ ac = $w.AC; dc = $w.DC; maxPerformance = $maxi }
}

function Invoke-UpdatesOff {
    Initialize-Backup | Out-Null
    if (-not (Test-Path -LiteralPath $DoKey)) { New-Item -Path $DoKey -Force | Out-Null }
    Set-ItemProperty -LiteralPath $DoKey -Name DODownloadMode -Value 0 -Type DWord
    $dk = Get-ItemProperty -LiteralPath $DoKey -Name DODownloadMode
    return [ordered]@{ DODownloadMode = [int]$dk.DODownloadMode }
}

function Invoke-Repair {
    Initialize-Backup | Out-Null
    & netsh winsock reset | Out-Null
    Assert-Exit 'netsh winsock reset'
    return [ordered]@{
        exitCode        = [int]$LASTEXITCODE
        restartRequired = $true
        message         = 'Pile reseau reinitialisee. Redemarrez Windows pour appliquer. La restauration n''annule pas cette action.'
    }
}

function Invoke-Restore {
    if (-not (Test-Path -LiteralPath $BackupPath)) { throw 'Aucune sauvegarde (backup.json) : rien a restaurer.' }
    $b = Read-Backup
    $guidSimple = ([string]$b.InterfaceGuid).Trim('{}')
    $ad = Get-NetAdapter -ErrorAction Stop | Where-Object { ([string]$_.InterfaceGuid).Trim('{}') -eq $guidSimple } | Select-Object -First 1
    if ($null -eq $ad) { $ad = Get-NetAdapter -InterfaceIndex ([int]$b.InterfaceIndex) -ErrorAction Stop }
    $idx = [int]$ad.InterfaceIndex
    $guidAccolades = '{' + $guidSimple + '}'
    $items = @()

    # 1. DNS (y compris le retour en automatique)
    $dnsAttendu = Format-DnsList ([string]$b.DnsManual)
    if ($dnsAttendu -eq '') {
        Set-DnsClientServerAddress -InterfaceIndex $idx -ResetServerAddresses
    }
    else {
        Set-DnsClientServerAddress -InterfaceIndex $idx -ServerAddresses @($dnsAttendu -split ',')
    }
    Clear-DnsClientCache
    $dnsReel = Format-DnsList (Get-DnsManual $guidAccolades)
    $items += [pscustomobject]@{
        name     = 'DNS'
        expected = $(if ($dnsAttendu -eq '') { 'automatique' } else { $dnsAttendu })
        actual   = $(if ($dnsReel -eq '') { 'automatique' } else { $dnsReel })
        ok       = ($dnsAttendu -eq $dnsReel)
    }

    # 2. Autotuning TCP
    $tcpAttendu = [string]$b.AutoTuningLevelLocal
    if ($tcpAttendu -eq '') {
        $items += [pscustomobject]@{ name = 'Autotuning TCP'; expected = 'non sauvegarde'; actual = $null; ok = $null }
    }
    else {
        $lvl = $tcpAttendu.ToLower()
        & netsh int tcp set global "autotuninglevel=$lvl" | Out-Null
        Assert-Exit 'netsh autotuninglevel'
        $tcpReel = ([string](Get-NetTCPSetting -SettingName Internet).AutoTuningLevelLocal).ToLower()
        $items += [pscustomobject]@{ name = 'Autotuning TCP'; expected = $lvl; actual = $tcpReel; ok = ($tcpReel -eq $lvl) }
    }

    # 3. Wi-Fi (economie d'energie)
    if ($null -eq $b.WifiPowerAC -or $null -eq $b.WifiPowerDC) {
        $items += [pscustomobject]@{ name = 'Wi-Fi'; expected = 'non sauvegarde'; actual = $null; ok = $null }
    }
    else {
        $ac = Get-DecFromHex ([string]$b.WifiPowerAC)
        $dc = Get-DecFromHex ([string]$b.WifiPowerDC)
        Set-WifiPower ([string]$ac) ([string]$dc)
        $w = Get-WifiPower
        $acReel = Get-DecFromHex $w.AC
        $dcReel = Get-DecFromHex $w.DC
        $items += [pscustomobject]@{
            name     = 'Wi-Fi'
            expected = ('secteur ' + $ac + ', batterie ' + $dc)
            actual   = ('secteur ' + $acReel + ', batterie ' + $dcReel)
            ok       = (($acReel -eq $ac) -and ($dcReel -eq $dc))
        }
    }

    # 4. Partage des mises a jour (DODownloadMode)
    if ($null -eq $b.DODownloadMode) {
        Remove-ItemProperty -LiteralPath $DoKey -Name DODownloadMode -ErrorAction SilentlyContinue
    }
    else {
        if (-not (Test-Path -LiteralPath $DoKey)) { New-Item -Path $DoKey -Force | Out-Null }
        Set-ItemProperty -LiteralPath $DoKey -Name DODownloadMode -Value ([int]$b.DODownloadMode) -Type DWord
    }
    $dk = Get-ItemProperty -LiteralPath $DoKey -Name DODownloadMode -ErrorAction SilentlyContinue
    $doReel = $null
    if ($null -ne $dk -and $null -ne $dk.DODownloadMode) { $doReel = [int]$dk.DODownloadMode }
    $doAttendu = $b.DODownloadMode
    $items += [pscustomobject]@{
        name     = 'Partage des mises a jour'
        expected = $(if ($null -eq $doAttendu) { 'absent (Windows decide)' } else { [string]$doAttendu })
        actual   = $(if ($null -eq $doReel) { 'absent (Windows decide)' } else { [string]$doReel })
        ok       = ($doReel -eq $doAttendu)
    }

    # 5. Ethernet econome en energie (EEE)
    if ($null -ne $b.PSObject.Properties['Eee']) {
        $attendu = [string]$b.Eee.Value
        $reel = $null
        try { $reel = Set-EeeValue ([string]$b.Eee.Name) ([string]$b.Eee.Keyword) $attendu } catch { $reel = $_.Exception.Message }
        $items += [pscustomobject]@{ name = 'Ethernet econome (EEE)'; expected = $attendu; actual = $reel; ok = ($reel -eq $attendu) }
    }

    Clear-DnsClientCache
    # 6. Reglages avances (TCP, carte) : valeur relue apres ecriture
    if ($null -ne $b.PSObject.Properties['Params']) {
        foreach ($prop in @($b.Params.PSObject.Properties)) {
            $attendu = [string]$prop.Value
            $reel = $null
            try {
                Set-ParamRaw ([string]$prop.Name) $attendu
                $reel = Get-ParamValue ([string]$prop.Name)
            }
            catch { $reel = $_.Exception.Message }
            $items += [pscustomobject]@{ name = ('Reglage ' + $prop.Name); expected = $attendu; actual = $reel; ok = ([string]$reel -eq $attendu) }
        }
    }

    # 7. Regles de priorite NetBoost supprimees
    $restantes = 0
    try { $null = Clear-QosRules; $restantes = @(Get-QosRules).Count } catch { $restantes = -1 }
    $libelleQos = 'regles restantes : ' + $restantes
    if ($restantes -eq 0) { $libelleQos = 'aucune regle NetBoost' }
    $items += [pscustomobject]@{ name = 'Priorite PC'; expected = 'aucune regle NetBoost'; actual = $libelleQos; ok = ($restantes -eq 0) }

    $tousOk = @($items | Where-Object { $_.ok -eq $false }).Count -eq 0
    return [ordered]@{ items = $items; allOk = $tousOk }
}

# ---------- Compteurs, reglages avances et priorite PC ----------

$TcpAutoValues       = @('Disabled', 'HighlyRestricted', 'Restricted', 'Normal', 'Experimental')
$TcpCongestionValues = @('NewReno', 'CUBIC', 'CTCP')
$TcpEcnValues        = @('Enabled', 'Disabled')
$RssValues           = @('Enabled', 'Disabled')
$NicParams           = @('ReceiveBuffers', 'TransmitBuffers', 'InterruptModeration', 'FlowControl', 'LsoV2IPv4')
$QosPrefix           = 'NetBoost-'

function Get-CountersData {
    # Compteurs d'octets de la carte qui sert a Internet. Le client calcule le debit.
    $info = Get-ActiveInfo
    $st = Get-NetAdapterStatistics -Name $info.Name -ErrorAction Stop
    $ms = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    return [ordered]@{
        name  = $info.Name
        type  = $info.Type
        speed = $info.Speed
        rx    = [int64]$st.ReceivedBytes
        tx    = [int64]$st.SentBytes
        t     = [int64]$ms
    }
}

function Get-OptionList([string[]]$valeurs, [string]$actuelle) {
    $liste = @($valeurs)
    if ($actuelle -ne '' -and ($liste -notcontains $actuelle)) { $liste = @($actuelle) + $liste }
    return @($liste | ForEach-Object { [ordered]@{ v = [string]$_; t = [string]$_ } })
}

function Get-ParamsData {
    # Reglages avances lisibles : TCP, repartition RSS, proprietes de la carte active.
    $tcp = Get-NetTCPSetting -SettingName Internet -ErrorAction Stop
    $auto = [string]$tcp.AutoTuningLevelLocal
    $cong = [string]$tcp.CongestionProvider
    $ecn = [string]$tcp.EcnCapability
    $liste = New-Object System.Collections.ArrayList
    [void]$liste.Add([ordered]@{ key = 'tcp.autotuning'; value = $auto; options = @(Get-OptionList $TcpAutoValues $auto) })
    [void]$liste.Add([ordered]@{ key = 'tcp.congestion'; value = $cong; options = @(Get-OptionList $TcpCongestionValues $cong) })
    [void]$liste.Add([ordered]@{ key = 'tcp.ecn'; value = $ecn; options = @(Get-OptionList $TcpEcnValues $ecn) })
    $off = Get-NetOffloadGlobalSetting -ErrorAction SilentlyContinue
    if ($null -ne $off) {
        $rss = [string]$off.ReceiveSideScaling
        [void]$liste.Add([ordered]@{ key = 'offload.rss'; value = $rss; options = @(Get-OptionList $RssValues $rss) })
    }
    $info = Get-ActiveInfo
    $props = @(Get-NetAdapterAdvancedProperty -Name $info.Name -ErrorAction SilentlyContinue)
    foreach ($nom in $NicParams) {
        $p = $props | Where-Object { [string]$_.RegistryKeyword -eq ('*' + $nom) } | Select-Object -First 1
        if ($null -eq $p) { continue }
        # Un pipeline sur une valeur nulle produit un element vide : on teste d'abord.
        $vals = @()
        $disp = @()
        if ($null -ne $p.ValidRegistryValues) { $vals = @($p.ValidRegistryValues | ForEach-Object { [string]$_ }) }
        if ($null -ne $p.ValidDisplayValues) { $disp = @($p.ValidDisplayValues | ForEach-Object { [string]$_ }) }
        $opts = New-Object System.Collections.ArrayList
        for ($i = 0; $i -lt $vals.Count; $i++) {
            $texte = $vals[$i]
            if ($disp.Count -eq $vals.Count) { $texte = $disp[$i] }
            [void]$opts.Add([ordered]@{ v = $vals[$i]; t = $texte })
        }
        if ($vals.Count -eq 0 -and $null -ne $p.NumericParameterMinValue -and $null -ne $p.NumericParameterMaxValue) {
            # Valeur numerique (tampons) : valeurs usuelles dans la plage du pilote, plus la valeur actuelle.
            $min = [int64]$p.NumericParameterMinValue
            $max = [int64]$p.NumericParameterMaxValue
            $cur = [int64]0
            $null = [int64]::TryParse([string](@($p.RegistryValue)[0]), [ref]$cur)
            $cands = @($min, $max, $cur, 64, 128, 256, 512, 1024, 2048) | Where-Object { $_ -ge $min -and $_ -le $max } | Sort-Object -Unique
            foreach ($c in @($cands)) { [void]$opts.Add([ordered]@{ v = [string]$c; t = [string]$c }) }
        }
        [void]$liste.Add([ordered]@{ key = ('nic.' + $nom); value = [string](@($p.RegistryValue)[0]); options = $opts.ToArray() })
    }
    return [ordered]@{ adapter = $info.Name; params = $liste.ToArray() }
}

function Get-ParamValue([string]$cle) {
    $trouves = @((Get-ParamsData).params | Where-Object { [string]$_.key -eq $cle })
    if ($trouves.Count -eq 0) { return $null }
    return [string]$trouves[0].value
}

function Set-ParamRaw([string]$cle, [string]$valeur) {
    # Ecriture sans sauvegarde : utilisee par Set-ParamAction et par la restauration.
    switch ($cle) {
        'tcp.autotuning' {
            if ($TcpAutoValues -notcontains $valeur) { throw 'Valeur refusee.' }
            Set-NetTCPSetting -SettingName Internet -AutoTuningLevelLocal $valeur -ErrorAction Stop | Out-Null
        }
        'tcp.congestion' {
            if ($TcpCongestionValues -notcontains $valeur) { throw 'Valeur refusee.' }
            Set-NetTCPSetting -SettingName Internet -CongestionProvider $valeur -ErrorAction Stop | Out-Null
        }
        'tcp.ecn' {
            if ($TcpEcnValues -notcontains $valeur) { throw 'Valeur refusee.' }
            Set-NetTCPSetting -SettingName Internet -EcnCapability $valeur -ErrorAction Stop | Out-Null
        }
        'offload.rss' {
            if ($RssValues -notcontains $valeur) { throw 'Valeur refusee.' }
            Set-NetOffloadGlobalSetting -ReceiveSideScaling $valeur -ErrorAction Stop | Out-Null
        }
        default {
            if ($cle -notlike 'nic.*') { throw 'Reglage inconnu.' }
            $nom = $cle.Substring(4)
            if ($NicParams -notcontains $nom) { throw 'Reglage inconnu.' }
            $info = Get-ActiveInfo
            $mot = '*' + $nom
            $p = Get-NetAdapterAdvancedProperty -Name $info.Name -RegistryKeyword $mot -ErrorAction Stop
            $ok = $false
            $n = [int64]0
            if ($null -ne $p.NumericParameterMinValue -and $null -ne $p.NumericParameterMaxValue) {
                if ([int64]::TryParse($valeur, [ref]$n)) { $ok = ($n -ge [int64]$p.NumericParameterMinValue -and $n -le [int64]$p.NumericParameterMaxValue) }
            }
            elseif ($null -ne $p.ValidRegistryValues) {
                $ok = (@($p.ValidRegistryValues | ForEach-Object { [string]$_ }) -contains $valeur)
            }
            if (-not $ok) { throw 'Valeur non proposee par la carte.' }
            Set-NetAdapterAdvancedProperty -Name $info.Name -RegistryKeyword $mot -RegistryValue $valeur -ErrorAction Stop | Out-Null
        }
    }
}

function Set-ParamAction([string]$cle, [string]$valeur) {
    $avant = Get-ParamValue $cle
    if ($null -eq $avant) { throw 'Reglage absent sur cette machine.' }
    $b = Initialize-Backup
    if ($null -eq $b.PSObject.Properties['Params']) {
        Add-Member -InputObject $b -NotePropertyName Params -NotePropertyValue ([pscustomobject]@{})
    }
    if ($null -eq $b.Params.PSObject.Properties[$cle]) {
        # Valeur d'origine gardee une seule fois, pour Tout restaurer.
        Add-Member -InputObject $b.Params -NotePropertyName $cle -NotePropertyValue $avant
        [IO.File]::WriteAllText($BackupPath, ($b | ConvertTo-Json -Depth 5), $Utf8)
    }
    Set-ParamRaw $cle $valeur
    $relu = Get-ParamValue $cle
    return [ordered]@{ key = $cle; value = $relu; ok = ([string]$relu -eq $valeur) }
}

function Get-QosRules {
    return @(Get-NetQosPolicy -ErrorAction SilentlyContinue | Where-Object { [string]$_.Name -like ($QosPrefix + '*') })
}

function Get-QosData {
    $liste = @(Get-QosRules | ForEach-Object {
        $bits = [double]$_.ThrottleRateActionBitsPerSecond
        $mbps = $null
        if ($bits -gt 0) { $mbps = [math]::Round($bits / 1000000, 2) }
        [ordered]@{ name = [string]$_.Name; app = [string]$_.AppPathNameMatchCondition; dscp = [int]$_.DSCPAction; limitMbps = $mbps }
    })
    return [ordered]@{ rules = $liste }
}

function Clear-QosRules {
    # Supprime uniquement les regles creees par NetBoost (prefixe NetBoost-).
    $regles = @(Get-QosRules)
    foreach ($r in $regles) { Remove-NetQosPolicy -Name ([string]$r.Name) -Confirm:$false -ErrorAction Stop | Out-Null }
    return $regles.Count
}

function Test-AppName([string]$nom) {
    return ($nom -match '^[A-Za-z0-9_.-]{1,64}\.exe$')
}

function Set-QosRules($prioritaires, $limitees, [double]$limiteMbps) {
    # Prioritaires : marquage DSCP 46 (EF). Limitees : plafond montant par application.
    $prio = @($prioritaires | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ -ne '' } | Select-Object -Unique)
    $lim = @($limitees | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ -ne '' } | Select-Object -Unique)
    foreach ($app in @($prio + $lim)) {
        if (-not (Test-AppName $app)) { throw ('Nom refuse : ' + $app + ' (attendu : programme.exe).') }
    }
    if (($prio.Count + $lim.Count) -gt 20) { throw 'Trop de regles : 20 maximum.' }
    if ($lim.Count -gt 0 -and ($limiteMbps -lt 0.5 -or $limiteMbps -gt 10000)) { throw 'Limite refusee : entre 0,5 et 10000 Mbit/s.' }
    $null = Clear-QosRules
    foreach ($app in $prio) {
        New-NetQosPolicy -Name ($QosPrefix + 'Prio-' + $app) -AppPathNameMatchCondition $app -DSCPAction 46 -ErrorAction Stop | Out-Null
    }
    $bits = [uint64][math]::Round($limiteMbps * 1000000)
    foreach ($app in $lim) {
        New-NetQosPolicy -Name ($QosPrefix + 'Limite-' + $app) -AppPathNameMatchCondition $app -ThrottleRateActionBitsPerSecond $bits -ErrorAction Stop | Out-Null
    }
    return Get-QosData
}

function Get-PingLiteData {
    # Mesure courte (4 echos) : sert a mesurer la latence pendant un telechargement.
    $info = Get-ActiveInfo
    $box = $null
    if ($info.Gateway) { $box = Test-Host 'Box' $info.Gateway 4 1 }
    $net = Test-Host 'Internet 1.1.1.1' '1.1.1.1' 4 1
    return [ordered]@{ box = $box; internet = $net }
}

# ---------- Routage API ----------

function Get-SystemData {
    # Dernier releve fait en arriere-plan (une mesure par seconde) : aucune attente ici.
    if ($null -eq $PerfSync.Data) { return [ordered]@{ ready = $false; error = [string]$PerfSync.Error } }
    return $PerfSync.Data
}

function Invoke-Api($ctx, [string]$methode, [string]$chemin) {
    $payload = $null
    if ($ctx.Request.HasEntityBody) {
        if ($ctx.Request.ContentLength64 -lt 0 -or $ctx.Request.ContentLength64 -gt 4096) {
            Send-Json $ctx $false $null 413 'Requete trop grande.'
            return
        }
        $lecteur = New-Object IO.StreamReader($ctx.Request.InputStream, [Text.Encoding]::UTF8)
        try { $corps = $lecteur.ReadToEnd() } finally { $lecteur.Close() }
        try { if ($corps.Trim() -ne '') { $payload = $corps | ConvertFrom-Json } }
        catch { Send-Json $ctx $false $null 400 'JSON invalide.'; return }
    }
    $route = $methode + ' ' + $chemin
    if ($route -eq 'GET /api/system' -and $null -ne $PerfSync.Json) {
        # Releve deja serialise par sysstats.ps1 : envoi direct, sans ConvertTo-Json ici.
        $corpsSysteme = '{"ok":true,"data":' + [string]$PerfSync.Json + '}'
        $octets = [Text.Encoding]::UTF8.GetBytes($corpsSysteme)
        $ctx.Response.StatusCode = 200
        $ctx.Response.ContentType = 'application/json; charset=utf-8'
        $ctx.Response.ContentLength64 = $octets.Length
        $ctx.Response.OutputStream.Write($octets, 0, $octets.Length)
        return
    }
    try {
        switch ($route) {
            'GET /api/status'     { $data = Get-StatusData }
            'GET /api/ethernet'   { $data = Get-EthernetData }
            'GET /api/live'       { $data = Get-LiveData }
            'GET /api/ping'       { $data = Get-PingData }
            'GET /api/dnstest'    { $data = Get-DnsTestData }
            'GET /api/apps'       { $data = Get-AppsData }
            'GET /api/counters'  { $data = Get-CountersData }
            'GET /api/system'    { $data = Get-SystemData }
            'GET /api/pinglite'  { $data = Get-PingLiteData }
            'GET /api/params'    { $data = Get-ParamsData }
            'POST /api/param'    { $data = Set-ParamAction ([string]$payload.key) ([string]$payload.value) }
            'GET /api/qos'       { $data = Get-QosData }
            'POST /api/qos'      { $data = Set-QosRules @($payload.priority) @($payload.limit) ([double]$payload.limitMbps) }
            'POST /api/qosclear' { $data = [ordered]@{ removed = (Clear-QosRules) } }
            'POST /api/dns'       { $data = Set-DnsChoice ([string]$payload.value) ([string]$payload.primary) ([string]$payload.secondary) }
            'POST /api/dnscheck'  { $data = Test-CustomDns ([string]$payload.value) }
            'POST /api/flush'     { $data = Invoke-FlushDns }
            'POST /api/tcp'       { $data = Invoke-TcpNormal }
            'POST /api/wifipower' { $data = Invoke-WifiMax }
            'POST /api/eee'       { $data = Invoke-EeeOff }
            'POST /api/updates'   { $data = Invoke-UpdatesOff }
            'POST /api/repair'    { $data = Invoke-Repair }
            'POST /api/restore'   { $data = Invoke-Restore }
            'POST /api/quit'      { $data = [ordered]@{ message = 'NetBoost est arrete.' }; $script:Running = $false }
            default               { Send-Json $ctx $false $null 404 'Action inconnue.'; return }
        }
    }
    catch {
        Write-Log ('Erreur sur ' + $route + ' : ' + $_.Exception.Message)
        Send-Json $ctx $false $null 500 $_.Exception.Message
        return
    }
    Send-Json $ctx $true $data
}

# ---------- Demarrage ----------

if (-not (Test-Path -LiteralPath $HtmlPath)) { throw 'index.html introuvable a cote de server.ps1.' }

# Performances du PC : espace d'execution separe qui releve une mesure par seconde.
$PerfPath = Join-Path $PSScriptRoot 'src\fastnet\data\sysstats.ps1'
if (-not (Test-Path -LiteralPath $PerfPath)) { throw 'sysstats.ps1 introuvable : gardez le dossier FastNet complet.' }
$PerfSync = [hashtable]::Synchronized(@{ Stop = $false; Data = $null; Json = $null; Error = $null })
$PerfSpace = [runspacefactory]::CreateRunspace()
$PerfSpace.Open()
$PerfSpace.SessionStateProxy.SetVariable('Sync', $PerfSync)
$PerfShell = [powershell]::Create()
$PerfShell.Runspace = $PerfSpace
[void]$PerfShell.AddScript([IO.File]::ReadAllText($PerfPath, [Text.Encoding]::UTF8))
[void]$PerfShell.BeginInvoke()

$listener = $null
$url = $null
foreach ($port in 8765..8770) {
    $candidat = 'http://localhost:' + $port + '/'
    $essai = New-Object System.Net.HttpListener
    $essai.Prefixes.Add($candidat)
    try {
        $essai.Start()
        $listener = $essai
        $url = $candidat
        break
    }
    catch {
        $essai.Close()
    }
}
if ($null -eq $listener) { throw 'Aucun port libre entre 8765 et 8770.' }

Write-Log ('NetBoost demarre sur ' + $url)
Write-Log 'Gardez cette fenetre ouverte. Utilisez le bouton Quitter dans la page.'
if (-not $NoBrowser) { Start-Process $url }

while ($script:Running) {
    $ctx = $null
    try {
        $ctx = $listener.GetContext()
    }
    catch {
        if (-not $listener.IsListening) { break }
        Write-Log ('Connexion ignoree : ' + $_.Exception.Message)
        continue
    }
    try {
        $methode = $ctx.Request.HttpMethod
        $chemin = $ctx.Request.Url.AbsolutePath
        $ctx.Response.Headers['Cache-Control'] = 'no-store'
        $ctx.Response.Headers['X-Content-Type-Options'] = 'nosniff'
        $ctx.Response.Headers['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self' https://speed.cloudflare.com; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        # Contre le DNS rebinding : seul le nom local exact est servi.
        if (('http://' + [string]$ctx.Request.UserHostName + '/') -cne $url) {
            Send-Json $ctx $false $null 421 'Hote refuse.'
            continue
        }
        if ($methode -eq 'GET' -and $chemin -eq '/') {
            $html = [IO.File]::ReadAllText($HtmlPath, [Text.Encoding]::UTF8).Replace('__TOKEN__', $Token)
            $bytes = [Text.Encoding]::UTF8.GetBytes($html)
            $ctx.Response.StatusCode = 200
            $ctx.Response.ContentType = 'text/html; charset=utf-8'
            $ctx.Response.ContentLength64 = $bytes.Length
            $ctx.Response.OutputStream.Write($bytes, 0, $bytes.Length)
        }
        elseif ($chemin.StartsWith('/api/')) {
            if ([string]$ctx.Request.Headers['X-Token'] -cne $Token) {
                Send-Json $ctx $false $null 403 'Acces refuse : jeton absent ou faux.'
            }
            else {
                Invoke-Api $ctx $methode $chemin
            }
        }
        else {
            Send-Json $ctx $false $null 404 'Page introuvable.'
        }
    }
    catch {
        Write-Log ('Erreur : ' + $_.Exception.Message)
    }
    finally {
        if ($null -ne $ctx) { try { $ctx.Response.Close() } catch { } }
    }
}

$PerfSync.Stop = $true
try { $listener.Stop(); $listener.Close() } catch { }
Write-Log 'Serveur arrete.'
