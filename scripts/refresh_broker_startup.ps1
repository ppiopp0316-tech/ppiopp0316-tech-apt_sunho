#requires -Version 5.1
<#
Installs a per-user Windows Task Scheduler job for the nationwide broker DB.
The API key is encrypted by Windows DPAPI for this user only.
Only the validated VWorld snapshot and metadata are ever committed.
#>
[CmdletBinding()]
param(
    [ValidateSet('Install','Run')][string]$Mode = 'Install',
    [switch]$Force,
    [switch]$Interactive
)

$ErrorActionPreference = 'Stop'
$StateDir = Join-Path $env:LOCALAPPDATA 'SunhoBroker'
$KeyFile = Join-Path $StateDir 'key.dpapi'
$LastSuccess = Join-Path $StateDir 'last-success.txt'
$LogFile = Join-Path $StateDir 'refresh.log'
$InstalledScript = Join-Path $StateDir 'refresh_broker_startup.ps1'
$VenvDir = Join-Path $StateDir 'venv'
$PythonExe = Join-Path $VenvDir 'Scripts\python.exe'
$RepoUrl = 'https://github.com/ppiopp0316-tech/ppiopp0316-tech-apt_sunho.git'
$TaskName = 'SunhoBrokerWeeklyRefresh'
New-Item -ItemType Directory -Path $StateDir -Force | Out-Null

function Find-Git {
    $cmd = Get-Command git.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $paths = @(
        (Join-Path $env:ProgramFiles 'Git\cmd\git.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Git\cmd\git.exe')
    )
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path) { return $path }
    }
    throw 'Git for Windows is required. Install Git, then open a new PowerShell window.'
}

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed (exit $LASTEXITCODE): $([IO.Path]::GetFileName($Executable))"
    }
}

function Initialize-Python {
    if (Test-Path -LiteralPath $PythonExe) {
        & $PythonExe -c 'import pandas, requests' *> $null
        if ($LASTEXITCODE -eq 0) { return }
        Remove-Item -LiteralPath $VenvDir -Recurse -Force
    }
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if (-not $launcher) {
        throw 'Python 3 is required. Install the Python launcher and try again.'
    }
    # Prefer stable versions if already installed; otherwise use the default Python 3.
    $installed = (& $launcher.Source -0p 2>$null) -join " "
    $version = '-3'
    foreach ($candidate in @('3.12','3.13','3.14')) {
        if ($installed -match ('(?:-V:|-)' + [regex]::Escape($candidate) + '(?:\s|[.-])')) {
            $version = '-' + $candidate
            break
        }
    }
    Write-Host "Preparing Python environment ($version)..."
    Invoke-Checked -Executable $launcher.Source -Arguments @($version,'-m','venv',$VenvDir)
    try {
        Invoke-Checked -Executable $PythonExe -Arguments @(
            '-m','pip','install','--only-binary=:all:','pandas>=2.2,<4','requests>=2.31,<3'
        )
    } catch {
        throw 'Python package setup failed. Install Python 3.12 and rerun setup; no data was published.'
    }
    Invoke-Checked -Executable $PythonExe -Arguments @('-c','import pandas, requests')
}

function Invoke-Refresh {
    param([switch]$RunNow,[switch]$AllowInteractive)

    if (-not (Test-Path -LiteralPath $KeyFile)) { throw 'Saved API key is missing. Run setup again.' }
    if (-not (Test-Path -LiteralPath $PythonExe)) { throw 'Python environment is missing. Run setup again.' }
    if (-not $RunNow -and (Test-Path -LiteralPath $LastSuccess)) {
        $last = [DateTimeOffset]::MinValue
        if ([DateTimeOffset]::TryParse((Get-Content -LiteralPath $LastSuccess -Raw).Trim(), [ref]$last)) {
            if ([DateTimeOffset]::UtcNow -lt $last.AddDays(7)) {
                Write-Host 'Last successful collection is less than seven days old. Nothing to do.'
                return
            }
        }
    }

    $lockPath = Join-Path $StateDir 'refresh.lock'
    try {
        $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
    } catch {
        Write-Host 'Another refresh is running. Skipped.'
        return
    }
    $work = Join-Path $StateDir ('work-' + [Guid]::NewGuid().ToString('N'))
    $oldKey = [Environment]::GetEnvironmentVariable('VWORLD_API_KEY','Process')
    $oldPrompt = [Environment]::GetEnvironmentVariable('GIT_TERMINAL_PROMPT','Process')
    $oldGcm = [Environment]::GetEnvironmentVariable('GCM_INTERACTIVE','Process')
    $transcript = $false
    try {
        if ((Test-Path -LiteralPath $LogFile) -and ((Get-Item -LiteralPath $LogFile).Length -gt 5MB)) {
            Move-Item -LiteralPath $LogFile -Destination ($LogFile + '.previous') -Force
        }
        try {
            Start-Transcript -Path $LogFile -Append | Out-Null
            $transcript = $true
        } catch { Write-Host 'Log transcript unavailable; continuing.' }

        $git = Find-Git
        # DPAPI decrypts only for the Windows user that installed this task.
        $secure = ConvertTo-SecureString ((Get-Content -LiteralPath $KeyFile -Raw).Trim())
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try {
            $env:VWORLD_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
        if (-not $AllowInteractive) {
            $env:GIT_TERMINAL_PROMPT = '0'
            $env:GCM_INTERACTIVE = 'Never'
        } else {
            $env:GIT_TERMINAL_PROMPT = $null
            $env:GCM_INTERACTIVE = $null
        }

        Write-Host 'Downloading the latest project...'
        Invoke-Checked -Executable $git -Arguments @('clone','--depth','1','--single-branch','--branch','main',$RepoUrl,$work)
        Push-Location -LiteralPath $work
        try {
            Write-Host 'Checking API authentication...'
            Invoke-Checked -Executable $PythonExe -Arguments @('cloud/vworld-probe/probe.py')
            Write-Host 'Collecting and validating the complete nationwide snapshot...'
            Invoke-Checked -Executable $PythonExe -Arguments @('scripts/refresh_broker_vworld.py')
            foreach ($file in @('broker_vworld.csv.gz','broker_vworld_meta.json')) {
                if (-not (Test-Path -LiteralPath $file)) { throw "Validated output is missing: $file" }
            }

            & $git diff --quiet -- broker_vworld.csv.gz broker_vworld_meta.json
            $diff = $LASTEXITCODE
            if ($diff -eq 1) {
                Invoke-Checked -Executable $git -Arguments @('add','--','broker_vworld.csv.gz','broker_vworld_meta.json')
                Invoke-Checked -Executable $git -Arguments @(
                    '-c','user.name=Sunho Broker Refresh','-c','user.email=sunho-broker-refresh@users.noreply.github.com',
                    'commit','-m','Refresh validated nationwide broker data'
                )
                Write-Host 'Publishing the validated snapshot. First use may open GitHub sign-in.'
                Invoke-Checked -Executable $git -Arguments @('push','origin','HEAD:main')
            } elseif ($diff -ne 0) {
                throw "Git diff failed with exit code $diff."
            } else {
                Write-Host 'Validated snapshot is unchanged.'
            }

            [IO.File]::WriteAllText($LastSuccess,[DateTimeOffset]::UtcNow.ToString('o'))
            Write-Host 'SUCCESS: Nationwide broker refresh completed.'
        } finally {
            Pop-Location
        }
    } finally {
        [Environment]::SetEnvironmentVariable('VWORLD_API_KEY',$oldKey,'Process')
        [Environment]::SetEnvironmentVariable('GIT_TERMINAL_PROMPT',$oldPrompt,'Process')
        [Environment]::SetEnvironmentVariable('GCM_INTERACTIVE',$oldGcm,'Process')
        if ($transcript) { Stop-Transcript | Out-Null }
        if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
        $lock.Dispose()
    }
}

function Register-StartupJob {
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $InstalledScript + '" -Mode Run'
    $action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments
    $logon = New-ScheduledTaskTrigger -AtLogOn -User $user
    # Also check daily if the computer stays on; the seven-day guard avoids unnecessary downloads.
    $daily = New-ScheduledTaskTrigger -Daily -At ([DateTime]::Today.AddHours(9))
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 10) -ExecutionTimeLimit (New-TimeSpan -Hours 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($logon,$daily) -Principal $principal -Settings $settings -Description 'Collect verified nationwide broker data once per seven days, when this user logs in or remains logged in.' -Force | Out-Null
    Write-Host "SUCCESS: Startup task registered: $TaskName"
    Write-Host "Refresh log: $LogFile"
}

try {
    if ($Mode -eq 'Install') {
        $null = Find-Git
        Initialize-Python
        $secure = Read-Host 'Enter your VWorld API key (input is hidden)' -AsSecureString
        if ($secure.Length -eq 0) { throw 'No API key entered.' }
        ConvertFrom-SecureString $secure | Set-Content -LiteralPath $KeyFile -Encoding ASCII
        if ($PSCommandPath -ne $InstalledScript) {
            Copy-Item -LiteralPath $PSCommandPath -Destination $InstalledScript -Force
        }
        Invoke-Refresh -RunNow -AllowInteractive
        Register-StartupJob
    } else {
        Invoke-Refresh -RunNow:$Force -AllowInteractive:$Interactive
    }
} catch {
    Write-Error $_.Exception.Message
    exit 1
}
