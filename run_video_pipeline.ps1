[CmdletBinding()]
param(
    [switch]$Execute,
    [switch]$RebuildData,
    [switch]$LoadDashboard1x,
    [switch]$RebuildCatalog,
    [switch]$RerunExperiments,
    [switch]$AllowOverwriteExperimentResults,
    [switch]$BuildSummary,
    [switch]$AllowOverwriteSummary,
    [switch]$LaunchDashboard
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

function Get-FileCount {
    param(
        [Parameter(Mandatory = $true)][string]$RelativeDirectory,
        [Parameter(Mandatory = $true)][string]$Pattern
    )

    $directory = Join-Path $ProjectRoot $RelativeDirectory
    if (-not (Test-Path -LiteralPath $directory -PathType Container)) {
        return 0
    }

    return @(Get-ChildItem -LiteralPath $directory -Filter $Pattern -File).Count
}

function Invoke-PythonScript {
    param(
        [Parameter(Mandatory = $true)][string]$RelativePath,
        [string[]]$ScriptArguments = @()
    )

    $scriptPath = Join-Path $ProjectRoot $RelativePath
    if (-not (Test-Path -LiteralPath $scriptPath -PathType Leaf)) {
        throw "Skrip tidak ditemukan: $scriptPath"
    }

    Write-Host "`n> $Python $scriptPath $($ScriptArguments -join ' ')" -ForegroundColor Cyan
    Push-Location $ProjectRoot
    try {
        & $Python $scriptPath @ScriptArguments
        if ($LASTEXITCODE -ne 0) {
            throw "Tahap gagal dengan exit code $LASTEXITCODE`: $RelativePath"
        }
    }
    finally {
        Pop-Location
    }
}

function Invoke-Stage {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][scriptblock]$Action
    )

    Write-Host "`n========== $Name ==========" -ForegroundColor Yellow
    & $Action
    Write-Host "Selesai: $Name" -ForegroundColor Green
}

function Test-ExistingResultFiles {
    param([Parameter(Mandatory = $true)][string[]]$RelativePaths)

    $existing = @()
    foreach ($relativePath in $RelativePaths) {
        $path = Join-Path $ProjectRoot $relativePath
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            $existing += $path
        }
    }
    return $existing
}

$rawCount = Get-FileCount "01_RAW_GRIB" "*.grib"
$tabularCount = Get-FileCount "03_TABULAR" "era5_*.csv"
$cleanedCount = Get-FileCount "04_CLEANED" "era5_*.csv"
$parquetCount = Get-FileCount "04_PARQUET" "era5_*.parquet"
$scale1Path = Join-Path $ProjectRoot "07_BENCHMARK\simulated_data\era5_1x.parquet"
$scale100Path = Join-Path $ProjectRoot "07_BENCHMARK\simulated_data\era5_100x.parquet"

Write-Host "ERA5 pipeline video/demo runner" -ForegroundColor Cyan
Write-Host "Project: $ProjectRoot"
Write-Host "Input GRIB: $rawCount / 27"
Write-Host "Extracted CSV: $tabularCount / 27"
Write-Host "Clean CSV: $cleanedCount / 27"
Write-Host "Parquet: $parquetCount / 27"
Write-Host "1x dataset: $(Test-Path -LiteralPath $scale1Path)"
Write-Host "100x dataset: $(Test-Path -LiteralPath $scale100Path)"
Write-Host "Catatan: pipeline dimulai dari GRIB lokal; skrip unduh CDS tidak tersedia."

if (-not $Execute) {
    Write-Host "`nMode pratinjau: belum ada skrip proyek yang dijalankan atau data yang diubah."
    Write-Host "Jalankan -Execute untuk validasi dan tahapan yang belum memiliki output."
    Write-Host "Gunakan -RebuildData untuk memproses ulang GRIB dan menimpa output ETL."
    Write-Host "Pemuatan database, katalog, eksperimen, visualisasi ringkasan, dan dashboard harus dipilih eksplisit."
    return
}

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Python virtual environment tidak ditemukan: $Python"
}
if ($rawCount -ne 27) {
    throw "Diperlukan 27 file GRIB di 01_RAW_GRIB; ditemukan $rawCount."
}

$confirmation = Read-Host "Pipeline akan menjalankan tahapan terpilih. Ketik RUN untuk melanjutkan"
if ($confirmation -cne "RUN") {
    Write-Host "Dibatalkan; tidak ada tahapan yang dijalankan."
    return
}

Invoke-Stage "Ekstraksi GRIB ke CSV" {
    if ($RebuildData -or $tabularCount -ne 27) {
        if (-not $RebuildData -and $tabularCount -ne 0) {
            throw "Output ekstraksi tidak lengkap ($tabularCount/27). Tinjau output atau jalankan dengan -RebuildData."
        }
        Invoke-PythonScript "scripts\extract_grib_to_tabular.py"
    }
    else {
        Write-Host "Dilewati: 27 output ekstraksi sudah tersedia."
    }
}

Invoke-Stage "Pembersihan data" {
    $currentCount = Get-FileCount "04_CLEANED" "era5_*.csv"
    if ($RebuildData -or $currentCount -ne 27) {
        if (-not $RebuildData -and $currentCount -ne 0) {
            throw "Output pembersihan tidak lengkap ($currentCount/27). Tinjau output atau jalankan dengan -RebuildData."
        }
        if ((Get-FileCount "03_TABULAR" "era5_*.csv") -ne 27) {
            throw "Tahap ekstraksi belum menghasilkan 27 CSV."
        }
        Invoke-PythonScript "scripts\clean_tabular.py"
    }
    else {
        Write-Host "Dilewati: 27 output bersih sudah tersedia."
    }
}

Invoke-Stage "Konversi CSV ke Parquet" {
    $currentCount = Get-FileCount "04_PARQUET" "era5_*.parquet"
    if ($RebuildData -or $currentCount -ne 27) {
        if (-not $RebuildData -and $currentCount -ne 0) {
            throw "Output Parquet tidak lengkap ($currentCount/27). Tinjau output atau jalankan dengan -RebuildData."
        }
        if ((Get-FileCount "04_CLEANED" "era5_*.csv") -ne 27) {
            throw "Tahap pembersihan belum menghasilkan 27 CSV."
        }
        Invoke-PythonScript "scripts\convert_csv_to_parquet.py"
    }
    else {
        Write-Host "Dilewati: 27 output Parquet sudah tersedia."
    }
}

Invoke-Stage "Validasi dataset dan integritas Parquet" {
    Invoke-PythonScript "scripts\validate_dataset_era5.py"
    Invoke-PythonScript "scripts\validate_parquet_integrity.py"
}

Invoke-Stage "Menyiapkan dataset 1x" {
    if (-not (Test-Path -LiteralPath $scale1Path -PathType Leaf)) {
        Invoke-PythonScript "scripts\generate_scaled_dataset.py" @("1")
    }
    else {
        Write-Host "Dilewati: dataset 1x sudah tersedia."
    }
}

if ($LoadDashboard1x) {
    Invoke-Stage "Memuat data 1x ke ScyllaDB" {
        Invoke-PythonScript "05_DATABASE\scylladb\scripts\load_dashboard_1x.py"
    }
}

if ($RebuildCatalog) {
    Invoke-Stage "Membangun ulang katalog GRID_005 di MongoDB" {
        Invoke-PythonScript "05_DATABASE\mongodb\scripts\build_extreme_catalog_grid005.py"
    }
}

if ($RerunExperiments) {
    if (-not (Test-Path -LiteralPath $scale100Path -PathType Leaf)) {
        throw "Dataset 100x tidak ditemukan: $scale100Path"
    }

    $experimentOutputs = @(
        "05_DATABASE\mongodb\03_PROCESSED\grid005_hourly_wind_labels_1x.parquet",
        "05_DATABASE\mongodb\03_PROCESSED\grid005_daily_extreme_catalog.csv",
        "08_QUERY_BENCHMARK\results\extreme_fg10_grid005\q1_end_to_end_raw.csv",
        "08_QUERY_BENCHMARK\results\extreme_fg10_grid005\q1_end_to_end_summary.csv",
        "08_QUERY_BENCHMARK\results\extreme_fg10_grid005\q2_end_to_end_raw.csv",
        "08_QUERY_BENCHMARK\results\extreme_fg10_grid005\q2_end_to_end_summary.csv",
        "08_QUERY_BENCHMARK\results\extreme_fg10_grid005\inferential_tests_paired_wilcoxon.csv",
        "08_QUERY_BENCHMARK\results\raw\q3_hdfs_100x_raw.csv",
        "08_QUERY_BENCHMARK\results\summary\q3_hdfs_100x_summary.csv",
        "08_QUERY_BENCHMARK\results\summary\q3_hdfs_100x_inferential_tests.csv"
    )
    $existingResults = @(Test-ExistingResultFiles $experimentOutputs)
    if ($existingResults.Count -gt 0 -and -not $AllowOverwriteExperimentResults) {
        throw "Hasil eksperimen sudah ada. Simpan/cadangkan hasil lama lalu tambahkan -AllowOverwriteExperimentResults jika memang ingin menjalankan ulang."
    }

    Invoke-Stage "Menjalankan ulang eksperimen (MongoDB, ScyllaDB, dan HDFS harus aktif)" {
        Invoke-PythonScript "05_DATABASE\mongodb\scripts\build_extreme_catalog_grid005.py"
        Invoke-PythonScript "08_QUERY_BENCHMARK\scripts\benchmark_extreme_fg10_grid005.py"
        Invoke-PythonScript "08_QUERY_BENCHMARK\scripts\analyze_final_benchmark_grid005.py" @(
            "--results-dir",
            ".\08_QUERY_BENCHMARK\results\extreme_fg10_grid005"
        )
        Invoke-PythonScript "08_QUERY_BENCHMARK\scripts\benchmark_q3_hdfs.py"
        Invoke-PythonScript "08_QUERY_BENCHMARK\scripts\analyze_q3_hdfs.py"
    }
}

if ($BuildSummary) {
    $summaryDirectory = Join-Path $ProjectRoot "08_QUERY_BENCHMARK\results\project_summary_visuals"
    $summaryFiles = @()
    if (Test-Path -LiteralPath $summaryDirectory -PathType Container) {
        $summaryFiles = @(Get-ChildItem -LiteralPath $summaryDirectory -File)
    }
    if ($summaryFiles.Count -gt 0 -and -not $AllowOverwriteSummary) {
        throw "Visualisasi ringkasan sudah ada. Tambahkan -AllowOverwriteSummary untuk membuat ulang dan menimpa output."
    }

    Invoke-Stage "Membuat visualisasi ringkasan" {
        Invoke-PythonScript "08_QUERY_BENCHMARK\scripts\plot_project_summary.py"
    }
}

if ($LaunchDashboard) {
    Invoke-Stage "Menjalankan dashboard Streamlit" {
        $dashboard = Join-Path $ProjectRoot "09_DASHBOARD\app.py"
        if (-not (Test-Path -LiteralPath $dashboard -PathType Leaf)) {
            throw "Dashboard tidak ditemukan: $dashboard"
        }
        Write-Host "Dashboard berjalan. Tekan Ctrl+C untuk menghentikannya."
        Push-Location $ProjectRoot
        try {
            & $Python -m streamlit run $dashboard
            if ($LASTEXITCODE -ne 0) {
                throw "Streamlit berhenti dengan exit code $LASTEXITCODE."
            }
        }
        finally {
            Pop-Location
        }
    }
}

Write-Host "`nPipeline selesai." -ForegroundColor Green
