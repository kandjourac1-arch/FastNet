# NetBoost - echantillonnage des performances du PC (PowerShell 5.1).
# Aucun accent dans ce fichier.
# Lance par server.ps1 dans un espace d'execution separe : une mesure par seconde
# est rangee dans $Sync.Data, et le serveur HTTP ne fait que la lire.
# Sources : compteurs de performance Windows (ceux du gestionnaire de taches),
# CIM et stockage. Aucune donnee ne quitte ce PC.

$ErrorActionPreference = 'Continue'
$Pcs = @{}
$Listes = @{}
$DatesEnumeration = @{}
$Fiabilite = @{ Moment = $null; Valeurs = @{} }
$Statique = @{}
$ProcPrev = @{}
$NbLogiques = [Math]::Max(1, [Environment]::ProcessorCount)

# ---------- Compteurs ----------

function New-Compteur([string]$categorie, [string]$compteur, [string]$instance) {
    try {
        if ($instance -eq '') { return New-Object System.Diagnostics.PerformanceCounter($categorie, $compteur, $true) }
        return New-Object System.Diagnostics.PerformanceCounter($categorie, $compteur, $instance, $true)
    }
    catch { return $null }
}

function Get-Compteur([string]$categorie, [string]$compteur, [string]$instance = '') {
    # Les taux (octets/s, %) ne sont justes qu'a partir de la 2e lecture : les compteurs
    # restent ouverts entre deux mesures.
    $cle = $categorie + '|' + $instance + '|' + $compteur
    if ($Pcs.ContainsKey($cle)) { return $Pcs[$cle] }
    $c = New-Compteur $categorie $compteur $instance
    if ($null -ne $c) { $Pcs[$cle] = $c }
    return $c
}

function Lire([string]$categorie, [string]$compteur, [string]$instance = '') {
    $c = Get-Compteur $categorie $compteur $instance
    if ($null -eq $c) { return $null }
    try {
        $v = [double]$c.NextValue()
        if ([double]::IsNaN($v) -or [double]::IsInfinity($v)) { return $null }
        return $v
    }
    catch { return $null }
}

function Get-Instances([string]$categorie) {
    try { return @([Diagnostics.PerformanceCounterCategory]::new($categorie).GetInstanceNames()) }
    catch { return @() }
}

function Update-Listes([DateTime]$maintenant) {
    # Les instances changent : relues toutes les 30 s. Les disques changent rarement et leur
    # enumeration prend environ 6 s : relues toutes les 10 minutes seulement.
    $delais = @{ 'PhysicalDisk' = 600 }
    foreach ($categorie in @('Processor Information', 'PhysicalDisk', 'Network Interface', 'GPU Engine', 'GPU Adapter Memory')) {
        $delai = 30
        if ($delais.ContainsKey($categorie)) { $delai = $delais[$categorie] }
        if ($DatesEnumeration.ContainsKey($categorie) -and ($maintenant - $DatesEnumeration[$categorie]).TotalSeconds -lt $delai) { continue }
        $DatesEnumeration[$categorie] = $maintenant
        $noms = @(Get-Instances $categorie)
        $Listes[$categorie] = $noms
        $prefixe = $categorie + '|'
        foreach ($cle in @($Pcs.Keys | Where-Object { $_.StartsWith($prefixe) })) {
            $instance = ($cle.Split('|'))[1]
            if ($noms -notcontains $instance) {
                try { $Pcs[$cle].Dispose() } catch { }
                $Pcs.Remove($cle)
            }
        }
    }
}

function Limiter($valeur, [double]$min, [double]$max) {
    if ($null -eq $valeur) { return $null }
    return [Math]::Min($max, [Math]::Max($min, [double]$valeur))
}

function Arrondir($valeur, [int]$chiffres = 1) {
    if ($null -eq $valeur) { return $null }
    return [Math]::Round([double]$valeur, $chiffres)
}

# ---------- Donnees fixes (lues une seule fois) ----------

function Get-Cim([string]$classe) {
    # Toujours un tableau : un objet CIM seul n'a pas de propriete Count.
    # Les premieres requetes CIM d'un espace d'execution neuf reviennent parfois vides :
    # on reessaie brievement avant de renoncer.
    for ($essai = 1; $essai -le 3; $essai++) {
        try {
            $resultat = @(Get-CimInstance -ClassName $classe -ErrorAction Stop)
            if ($resultat.Count -gt 0) { return ,$resultat }
        }
        catch {
            $script:DerniereErreur = 'CIM ' + $classe + ' : ' + $_.Exception.Message
        }
        Start-Sleep -Milliseconds 400
    }
    return ,@()
}

function Get-TypeMemoire($code) {
    switch ([int]$code) {
        20 { return 'DDR' }
        21 { return 'DDR2' }
        24 { return 'DDR3' }
        26 { return 'DDR4' }
        34 { return 'DDR5' }
        default { return $null }
    }
}

function Get-FormeMemoire($code) {
    switch ([int]$code) {
        8 { return 'DIMM' }
        12 { return 'SO-DIMM' }
        default { return $null }
    }
}

function Initialiser-Statique {
    try {
        $Statique.administrateur = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    }
    catch { $Statique.administrateur = $false }
    $os = Get-Cim 'Win32_OperatingSystem'
    if ($os.Count -gt 0) {
        $Statique.systeme = [ordered]@{ name = ([string]$os[0].Caption).Trim(); version = [string]$os[0].Version; build = [string]$os[0].BuildNumber }
    }
    $cpus = Get-Cim 'Win32_Processor'
    if ($cpus.Count -gt 0) {
        $c = $cpus[0]
        $coeurs = 0
        $logiques = 0
        foreach ($p in $cpus) { $coeurs += [int]$p.NumberOfCores; $logiques += [int]$p.NumberOfLogicalProcessors }
        $Statique.processeur = [ordered]@{
            name = ([string]$c.Name).Trim()
            manufacturer = [string]$c.Manufacturer
            cores = $coeurs
            logicalProcessors = $logiques
            sockets = $cpus.Count
            maxMHz = [double]$c.MaxClockSpeed
            l2KB = [double]$c.L2CacheSize
            l3KB = [double]$c.L3CacheSize
            virtualization = [bool]$c.VirtualizationFirmwareEnabled
        }
    }
    $ordi = Get-Cim 'Win32_ComputerSystem'
    $tableaux = Get-Cim 'Win32_PhysicalMemoryArray'
    $emplacements = 0
    foreach ($t in $tableaux) { $emplacements += [int]$t.MemoryDevices }
    $modules = @(Get-Cim 'Win32_PhysicalMemory' | ForEach-Object {
        [ordered]@{
            slot = [string]$_.DeviceLocator
            capacityBytes = [double]$_.Capacity
            speed = [double]$_.Speed
            configuredSpeed = [double]$_.ConfiguredClockSpeed
            type = (Get-TypeMemoire $_.SMBIOSMemoryType)
            form = (Get-FormeMemoire $_.FormFactor)
            part = ([string]$_.PartNumber).Trim()
        }
    })
    $totalRam = $null
    if ($ordi.Count -gt 0) { $totalRam = [double]$ordi[0].TotalPhysicalMemory }
    $Statique.memoire = [ordered]@{ totalBytes = $totalRam; slots = $emplacements; slotsUsed = $modules.Count; modules = $modules }
    $Statique.gpu = @(Get-Cim 'Win32_VideoController' | ForEach-Object {
        $date = $null
        if ($_.DriverDate) { $date = ([datetime]$_.DriverDate).ToString('yyyy-MM-dd') }
        [ordered]@{ name = [string]$_.Name; driverVersion = [string]$_.DriverVersion; driverDate = $date; ramBytes = [double]$_.AdapterRAM }
    })
    try {
        $Statique.disques = @(Get-PhysicalDisk | ForEach-Object {
            [ordered]@{
                number = [int]$_.DeviceId
                name = ([string]$_.FriendlyName).Trim()
                mediaType = [string]$_.MediaType
                busType = [string]$_.BusType
                sizeBytes = [double]$_.Size
                health = [string]$_.HealthStatus
            }
        })
    }
    catch { $Statique.disques = @() }
}

function Mettre-A-Jour-Fiabilite([DateTime]$maintenant) {
    # Temperature et usure des disques : Windows ne les donne qu'aux administrateurs. Relu toutes les 60 s.
    if ($null -ne $Fiabilite.Moment -and ($maintenant - $Fiabilite.Moment).TotalSeconds -lt 60) { return }
    if ($Statique.administrateur -ne $true) { return }
    $Fiabilite.Moment = $maintenant
    $valeurs = @{}
    try {
        foreach ($d in @(Get-PhysicalDisk)) {
            $numero = [int]$d.DeviceId
            try {
                $r = $d | Get-StorageReliabilityCounter -ErrorAction Stop
                $valeurs[$numero] = [ordered]@{
                    available = $true
                    temperature = $r.Temperature
                    temperatureMax = $r.TemperatureMax
                    wearPercent = $r.Wear
                    powerOnHours = $r.PowerOnHours
                    readErrors = $r.ReadErrorsTotal
                    writeErrors = $r.WriteErrorsTotal
                }
            }
            catch {
                $valeurs[$numero] = [ordered]@{ available = $false; reason = 'Windows refuse la lecture : droits administrateur requis.' }
            }
        }
    }
    catch { }
    $Fiabilite.Valeurs = $valeurs
}

# ---------- Sections de mesure ----------

function Utilisation-Processeur {
    # Compteur du gestionnaire des taches ; a defaut, le temps processeur classique (sans valeur au tout premier releve).
    $valeur = Lire 'Processor Information' '% Processor Utility' '_Total'
    if ($null -eq $valeur) { $valeur = Lire 'Processor' '% Processor Time' '_Total' }
    return $valeur
}

function Get-SectionProcesseur([double]$dt) {
    $coeurs = New-Object System.Collections.ArrayList
    foreach ($i in @($Listes['Processor Information'] | Where-Object { $_ -ne '_Total' })) {
        [void]$coeurs.Add((Arrondir (Limiter (Lire 'Processor Information' '% Processor Utility' $i) 0 100)))
    }
    $fixe = $Statique.processeur
    return [ordered]@{
        name = $fixe.name
        manufacturer = $fixe.manufacturer
        cores = $fixe.cores
        logicalProcessors = $fixe.logicalProcessors
        sockets = $fixe.sockets
        maxMHz = $fixe.maxMHz
        l2KB = $fixe.l2KB
        l3KB = $fixe.l3KB
        virtualization = $fixe.virtualization
        utilization = (Arrondir (Limiter (Utilisation-Processeur) 0 100))
        frequencyMHz = (Arrondir (Lire 'Processor Information' 'Processor Frequency' '_Total') 0)
        percentMaxFrequency = (Arrondir (Lire 'Processor Information' '% of Maximum Frequency' '_Total') 0)
        perCore = @($coeurs.ToArray())
        processes = (Lire 'System' 'Processes')
        threads = (Lire 'System' 'Threads')
        handles = (Lire 'Process' 'Handle Count' '_Total')
        uptimeSeconds = (Arrondir (Lire 'System' 'System Up Time') 0)
    }
}

function Get-SectionMemoire {
    $fixe = $Statique.memoire
    $total = $null
    $modules = @()
    $emplacements = $null
    $utilises = $null
    if ($null -ne $fixe) {
        $total = $fixe.totalBytes
        $modules = $fixe.modules
        $emplacements = $fixe.slots
        $utilises = $fixe.slotsUsed
    }
    $dispo = Lire 'Memory' 'Available Bytes'
    $used = $null
    if ($null -ne $total -and $null -ne $dispo) { $used = $total - $dispo }
    return [ordered]@{
        totalBytes = $total
        usedBytes = $used
        availableBytes = $dispo
        committedBytes = (Lire 'Memory' 'Committed Bytes')
        commitLimitBytes = (Lire 'Memory' 'Commit Limit')
        cachedBytes = (Lire 'Memory' 'Cache Bytes')
        pagedPoolBytes = (Lire 'Memory' 'Pool Paged Bytes')
        nonpagedPoolBytes = (Lire 'Memory' 'Pool Nonpaged Bytes')
        pagesPerSec = (Arrondir (Lire 'Memory' 'Pages/sec') 1)
        slots = $emplacements
        slotsUsed = $utilises
        modules = $modules
    }
}

function Get-SectionDisques {
    $liste = New-Object System.Collections.ArrayList
    foreach ($i in @($Listes['PhysicalDisk'] | Where-Object { $_ -ne '_Total' })) {
        if ($i -notmatch '^(\d+)\s*(.*)$') { continue }
        $numero = [int]$Matches[1]
        $lettres = $Matches[2].Trim()
        $fixe = $null
        foreach ($d in @($Statique.disques)) { if ($d.number -eq $numero) { $fixe = $d } }
        $reponse = Lire 'PhysicalDisk' 'Avg. Disk sec/Transfer' $i
        $fiab = $Fiabilite.Valeurs[$numero]
        if ($Statique.administrateur -ne $true) { $fiab = [ordered]@{ available = $false; reason = 'Droits administrateur requis (NetBoost.bat sans --no-admin).' } }
        elseif ($null -eq $fiab) { $fiab = [ordered]@{ available = $false; reason = 'Pas encore lu.' } }
        [void]$liste.Add([ordered]@{
            number = $numero
            letters = $lettres
            name = $fixe.name
            mediaType = $fixe.mediaType
            busType = $fixe.busType
            sizeBytes = $fixe.sizeBytes
            health = $fixe.health
            busyPercent = (Arrondir (Limiter (Lire 'PhysicalDisk' '% Disk Time' $i) 0 100))
            readBytesPerSec = (Arrondir (Lire 'PhysicalDisk' 'Disk Read Bytes/sec' $i) 0)
            writeBytesPerSec = (Arrondir (Lire 'PhysicalDisk' 'Disk Write Bytes/sec' $i) 0)
            responseMs = (Arrondir ($(if ($null -ne $reponse) { $reponse * 1000 } else { $null })) 2)
            queueLength = (Arrondir (Lire 'PhysicalDisk' 'Current Disk Queue Length' $i) 2)
            reliability = $fiab
        })
    }
    return @($liste.ToArray())
}

function Get-SectionGpu($snapshot) {
    $regPid = '^pid_(\d+)_'
    $regLuid = 'luid_0x[0-9A-Fa-f]+_0x[0-9A-Fa-f]+_phys_\d+'
    $regMoteur = 'engtype_(.+)$'
    $parLuid = @{}
    $moteursGlobaux = @{}
    $gpuParPid = @{}
    foreach ($i in @($Listes['GPU Engine'] | Where-Object { $_ -ne '_Total' })) {
        $u = Lire 'GPU Engine' 'Utilization Percentage' $i
        if ($null -eq $u) { continue }
        $luid = 'autre'
        if ($i -match $regLuid) { $luid = $Matches[0] }
        $type = ''
        if ($i -match $regMoteur) { $type = $Matches[1] }
        if (-not $parLuid.ContainsKey($luid)) { $parLuid[$luid] = @{} }
        if ($type -ne '') {
            $parLuid[$luid][$type] = [double]$parLuid[$luid][$type] + $u
            $moteursGlobaux[$type] = [double]$moteursGlobaux[$type] + $u
        }
        if ($i -match $regPid) {
            $idProc = [int]$Matches[1]
            $gpuParPid[$idProc] = [double]$gpuParPid[$idProc] + $u
        }
    }
    $adaptateurs = New-Object System.Collections.ArrayList
    $memoireParLuid = @{}
    foreach ($i in @($Listes['GPU Adapter Memory'] | Where-Object { $_ -ne '_Total' })) {
        $memoireParLuid[$i] = [ordered]@{
            dedicated = (Lire 'GPU Adapter Memory' 'Dedicated Usage' $i)
            shared = (Lire 'GPU Adapter Memory' 'Shared Usage' $i)
        }
    }
    $cles = @(@($parLuid.Keys) + @($memoireParLuid.Keys) | Sort-Object -Unique)
    $dedieeTotal = 0.0
    $partageTotal = 0.0
    $utilGlobal = $null
    foreach ($cle in $cles) {
        $moteurs = $parLuid[$cle]
        $util = $null
        if ($null -ne $moteurs) {
            $maxMoteur = 0.0
            foreach ($t in $moteurs.Keys) { if ($moteurs[$t] -gt $maxMoteur) { $maxMoteur = $moteurs[$t] } }
            $util = Arrondir (Limiter $maxMoteur 0 100)
            if ($null -eq $utilGlobal -or $util -gt $utilGlobal) { $utilGlobal = $util }
        }
        $mem = $memoireParLuid[$cle]
        $ded = $null
        $part = $null
        if ($null -ne $mem) {
            $ded = $mem.dedicated
            $part = $mem.shared
            $dedieeTotal += [double]$ded
            $partageTotal += [double]$part
        }
        [void]$adaptateurs.Add([ordered]@{ luid = $cle; utilization = $util; dedicatedBytes = $ded; sharedBytes = $part })
    }
    $moteurListe = New-Object System.Collections.ArrayList
    foreach ($t in $moteursGlobaux.Keys) { [void]$moteurListe.Add([ordered]@{ engine = $t; utilization = (Arrondir (Limiter $moteursGlobaux[$t] 0 100)) }) }
    $topProcessus = @()
    if ($null -ne $snapshot) {
        $topProcessus = @($gpuParPid.Keys | ForEach-Object {
            [pscustomobject]@{ id = [int]$_; name = $snapshot.Noms[[int]$_]; gpu = (Arrondir (Limiter $gpuParPid[$_] 0 100)) }
        } | Where-Object { $null -ne $_.name -and $_.gpu -gt 0 } | Sort-Object gpu -Descending | Select-Object -First 8)
    }
    $fixes = @($Statique.gpu)
    return [ordered]@{
        adapters = $fixes
        utilization = $utilGlobal
        dedicatedBytes = $dedieeTotal
        sharedBytes = $partageTotal
        byAdapter = @($adaptateurs.ToArray())
        engines = @($moteurListe | Sort-Object { $_.utilization } -Descending)
        processes = $topProcessus
    }
}

function Get-SectionReseau {
    $liste = New-Object System.Collections.ArrayList
    foreach ($i in @($Listes['Network Interface'] | Where-Object { $_ -ne '_Total' })) {
        $bande = Lire 'Network Interface' 'Current Bandwidth' $i
        if ($null -eq $bande -or $bande -le 0) { continue }
        [void]$liste.Add([ordered]@{
            name = $i
            linkBitsPerSec = $bande
            receivedBytesPerSec = (Arrondir (Lire 'Network Interface' 'Bytes Received/sec' $i) 0)
            sentBytesPerSec = (Arrondir (Lire 'Network Interface' 'Bytes Sent/sec' $i) 0)
        })
    }
    return @($liste.ToArray())
}

function Get-Processus([double]$dt) {
    # Temps CPU d'un processus : difference entre deux mesures, ramene a 100 % de tout le processeur.
    $liste = New-Object System.Collections.ArrayList
    $noms = @{}
    $nouveaux = @{}
    foreach ($p in [Diagnostics.Process]::GetProcesses()) {
        try {
            $id = [int]$p.Id
            $cpuMs = $p.TotalProcessorTime.TotalMilliseconds
            $ram = [double]$p.WorkingSet64
            $nom = [string]$p.ProcessName
        }
        catch { continue }
        $noms[$id] = $nom
        $nouveaux[$id] = $cpuMs
        $cpu = $null
        if ($ProcPrev.ContainsKey($id) -and $dt -gt 0) {
            $cpu = Limiter ((($cpuMs - $ProcPrev[$id]) / 1000.0) / $dt / $NbLogiques * 100.0) 0 100
        }
        [void]$liste.Add([pscustomobject]@{ id = $id; name = $nom; cpu = (Arrondir $cpu); ram = $ram })
    }
    $script:ProcPrev = $nouveaux
    return @{ Liste = @($liste.ToArray()); Noms = $noms }
}

function Get-SectionProcessus($snapshot) {
    if ($null -eq $snapshot) { return $null }
    $sans = @($snapshot.Liste | Where-Object { $_.id -ne 0 })
    $parCpu = @($sans | Where-Object { $null -ne $_.cpu } | Sort-Object cpu -Descending | Select-Object -First 12)
    $parRam = @($sans | Sort-Object ram -Descending | Select-Object -First 12)
    return [ordered]@{ count = $snapshot.Liste.Count; byCpu = $parCpu; byMemory = $parRam }
}

function Invoke-Section([string]$nom, [scriptblock]$bloc) {
    # Une section en panne ne bloque pas les autres : elle devient null.
    try { return (& $bloc) }
    catch {
        $script:DerniereErreur = $nom + ' : ' + $_.Exception.Message
        return $null
    }
}

function Construire-Donnees([double]$dt) {
    $maintenant = [DateTime]::UtcNow
    Update-Listes $maintenant
    Mettre-A-Jour-Fiabilite $maintenant
    # Le classement des processus est lourd (temps CPU de chaque processus) : relu toutes les 3 s.
    $script:DtProcessus += $dt
    if ($null -eq $script:DernierProcessus -or $script:DtProcessus -ge 3) {
        $script:DernierProcessus = Invoke-Section 'processus-snapshot' { Get-Processus $script:DtProcessus }
        $script:DtProcessus = 0
    }
    $snapshot = $script:DernierProcessus
    return [ordered]@{
        ready = $true
        time = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
        system = $Statique.systeme
        cpu = (Invoke-Section 'processeur' { Get-SectionProcesseur $dt })
        memory = (Invoke-Section 'memoire' { Get-SectionMemoire })
        disks = @(Invoke-Section 'disques' { Get-SectionDisques })
        gpu = (Invoke-Section 'gpu' { Get-SectionGpu $snapshot })
        network = @(Invoke-Section 'reseau' { Get-SectionReseau })
        processes = (Invoke-Section 'processus' { Get-SectionProcessus $snapshot })
    }
}

# ---------- Boucle ----------

$script:DerniereErreur = $null
$script:DernierProcessus = $null
$script:DtProcessus = 0
$dernierStatique = $null
function Statique-Incomplet {
    return ($null -eq $Statique.systeme -or $null -eq $Statique.processeur -or $null -eq $Statique.memoire -or $null -eq $Statique.memoire.totalBytes)
}

# Lecture de chauffe : les compteurs de taux ne donnent une valeur juste qu'a la 2e lecture.
[void](Utilisation-Processeur)
Start-Sleep -Milliseconds 500

$derniere = [DateTime]::UtcNow
while (-not $Sync.Stop) {
    $debut = [DateTime]::UtcNow
    try {
        # Donnees fixes (CIM) lues une fois, puis relues toutes les 10 s seulement si elles sont incompletes.
        if ($null -eq $dernierStatique -or ((Statique-Incomplet) -and ($debut - $dernierStatique).TotalSeconds -gt 10)) {
            $dernierStatique = $debut
            Initialiser-Statique
        }
        $dt = ($debut - $derniere).TotalSeconds
        if ($dt -le 0 -or $dt -gt 10) { $dt = 1 }
        $derniere = $debut
        $Sync.Data = Construire-Donnees $dt
        # Le JSON est fait ici, en arriere-plan : le serveur HTTP n'a plus qu'a l'envoyer.
        $Sync.Json = ConvertTo-Json -InputObject $Sync.Data -Depth 8 -Compress
        $Sync.Error = $script:DerniereErreur
        $script:DerniereErreur = $null
    }
    catch { $Sync.Error = [string]$_.Exception.Message }
    $reste = 1000 - ([DateTime]::UtcNow - $debut).TotalMilliseconds
    if ($reste -lt 100) { $reste = 100 }
    Start-Sleep -Milliseconds ([int]$reste)
}
