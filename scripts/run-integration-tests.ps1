
param(
    [ValidateSet("All", "Dexcom", "Skylight", "CrossProvider")]
    [string]$Provider = "All",

    [switch]$KeepCredentials
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false

$repoRoot = Split-Path -Parent $PSScriptRoot

# Credential environment variables.
$credentialVariables = @(
    "CGM_TEST_DEXCOM_REGION",
    "CGM_TEST_DEXCOM_USERNAME",
    "CGM_TEST_DEXCOM_PASSWORD",
    "CGM_TEST_SKYLIGHT_EMAIL",
    "CGM_TEST_SKYLIGHT_PASSWORD",
    "CGM_TEST_SKYLIGHT_FRAME_ID"
)

# Test execution environment variables.
$executionVariables = @(
    "CGM_RUN_LIVE_TESTS",
    "CGM_ALLOW_TEST_WRITES"
)

$managedVariables = $credentialVariables + $executionVariables

# Preserve original environment variables.
$originalEnvironment = @{}

foreach ($name in $managedVariables) {
    $originalEnvironment[$name] = (
        [Environment]::GetEnvironmentVariable($name, "Process")
    )
}


function Ensure-EnvironmentVariable {
    param(
        [string]$Name,
        [string]$Prompt,
        [switch]$Secret
    )

    $existing = [Environment]::GetEnvironmentVariable(
        $Name, "Process"
    )

    # Reuse existing environment variables.
    if (-not [string]::IsNullOrWhiteSpace($existing)) {
        Write-Host "Using existing $Name"
        return
    }

    # Prompt for missing credentials.
    if ($Secret) {
        $secureValue = Read-Host $Prompt -AsSecureString

        try {
            $value = (
                [PSCredential]::new("test", $secureValue)
            ).GetNetworkCredential().Password
        }
        finally {
            $secureValue.Dispose()
        }
    }
    else {
        $value = Read-Host $Prompt
    }

    # Reject empty credentials.
    if ([string]::IsNullOrWhiteSpace($value)) {
        throw "Required value missing: $Name"
    }

    [Environment]::SetEnvironmentVariable(
        $Name, $value, "Process"
    )
}


$exitCode = 1
$locationPushed = $false

try {
    # Execute from the repository root.
    Push-Location $repoRoot
    $locationPushed = $true

    # Verify Python is available.
    Get-Command python -ErrorAction Stop | Out-Null

    Write-Host ""
    Write-Host "Skylight CGM Bridge Integration Tests"
    Write-Host "Provider: $Provider"
    Write-Host "Mode: Read-only"
    Write-Host "Keep credentials: $KeepCredentials"
    Write-Host ""

    # Configure Dexcom credentials when required.
    if ($Provider -in @("All", "Dexcom", "CrossProvider")) {

        Ensure-EnvironmentVariable `
            -Name "CGM_TEST_DEXCOM_USERNAME" `
            -Prompt "Dexcom username"

        Ensure-EnvironmentVariable `
            -Name "CGM_TEST_DEXCOM_PASSWORD" `
            -Prompt "Dexcom password" `
            -Secret

        if ([string]::IsNullOrWhiteSpace(
            $env:CGM_TEST_DEXCOM_REGION
        )) {
            $env:CGM_TEST_DEXCOM_REGION = "us"
        }
    }

    # Configure Skylight credentials when required.
    if ($Provider -in @("All", "Skylight", "CrossProvider")) {

        Ensure-EnvironmentVariable `
            -Name "CGM_TEST_SKYLIGHT_EMAIL" `
            -Prompt "Skylight email"

        Ensure-EnvironmentVariable `
            -Name "CGM_TEST_SKYLIGHT_PASSWORD" `
            -Prompt "Skylight password" `
            -Secret

        Ensure-EnvironmentVariable `
            -Name "CGM_TEST_SKYLIGHT_FRAME_ID" `
            -Prompt "Skylight frame ID"
    }

    # Enable live read-only integration tests.
    # Explicitly disable calendar write tests.
    $env:CGM_RUN_LIVE_TESTS = "1"
    $env:CGM_ALLOW_TEST_WRITES = "0"

    # Select the requested integration test suite.
    switch ($Provider) {

        "All" {
            $testArgs = @(
                "-m", "unittest",
                "discover",
                "-s", "tests/integration/read_only",
                "-t", ".",
                "-v"
            )
        }

        "Dexcom" {
            $testArgs = @(
                "-m", "unittest",
                "tests.integration.read_only.test_dexcom",
                "-v"
            )
        }

        "Skylight" {
            $testArgs = @(
                "-m", "unittest",
                "tests.integration.read_only.test_skylight",
                "tests.integration.read_only.test_skylight_categories",
                "tests.integration.read_only.test_event_discovery",
                "-v"
            )
        }

        "CrossProvider" {
            $testArgs = @(
                "-m", "unittest",
                "tests.integration.read_only.test_integration",
                "-v"
            )
        }
    }

    Write-Host ""
    Write-Host "Running integration tests..."
    Write-Host ""

    # Execute Python and capture the test exit code.
    & python @testArgs

    $exitCode = $LASTEXITCODE

    Write-Host ""

    if ($exitCode -eq 0) {
        Write-Host "Integration tests passed." `
            -ForegroundColor Green
    }
    else {
        Write-Host "Integration tests failed." `
            -ForegroundColor Red
    }
}
catch {
    Write-Error $_.Exception.Message -ErrorAction Continue
    $exitCode = 1
}
finally {
    # Restore original environment variables.
    foreach ($name in $managedVariables) {

        # Retain credentials only when explicitly requested
        # and the integration tests completed successfully.
        if (
            $KeepCredentials -and
            $exitCode -eq 0 -and
            ($name -in $credentialVariables)
        ) {
            continue
        }

        if ($null -eq $originalEnvironment[$name]) {
            Remove-Item -LiteralPath "Env:$name" `
                -ErrorAction SilentlyContinue
        }
        else {
            [Environment]::SetEnvironmentVariable(
                $name,
                $originalEnvironment[$name],
                "Process"
            )
        }
    }

    # Restore the original working directory.
    if ($locationPushed) {
        Pop-Location
    }

    Write-Host ""

    if ($KeepCredentials -and $exitCode -eq 0) {
        Write-Host "Credentials retained for this PowerShell session." `
            -ForegroundColor Green

        Write-Host "Original test execution flags restored."
    }
    else {
        Write-Host "Original environment restored."
    }
}

# Preserve the integration test exit code.
exit $exitCode
