param(
    [string]$Profile = 'cloud-image-resizer',
    [string]$Region = 'ap-southeast-2',
    [string]$StackName = 'cloud-image-resizer',
    [string]$AwsExe = 'aws',
    [string]$PythonExe = 'python',
    [string]$NodeExe = 'node'
)

$ErrorActionPreference = 'Stop'
$env:AWS_PAGER = ''
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

function Invoke-Aws {
    param([string[]]$Arguments)
    $result = & $AwsExe @Arguments --profile $Profile --region $Region --no-cli-pager
    if ($LASTEXITCODE -ne 0) { throw ('AWS command failed: ' + ($Arguments -join ' ')) }
    return $result
}

$identity = Invoke-Aws -Arguments @('sts', 'get-caller-identity', '--output', 'json') | ConvertFrom-Json
$accountId = $identity.Account
$artifactBucket = "cir-$accountId-$Region-artifacts"
$uploadBucket = "cir-$accountId-$Region-uploads"
$resultBucket = "cir-$accountId-$Region-results"
$buildRoot = Join-Path $repositoryRoot ('build\aws\' + [guid]::NewGuid().ToString('N'))
$packageRoot = Join-Path $buildRoot 'package'
New-Item -ItemType Directory -Force -Path $packageRoot | Out-Null

Write-Output 'Building the Python 3.13 Linux deployment package'
& $PythonExe -m pip install --quiet --progress-bar off --disable-pip-version-check --platform manylinux2014_x86_64 --implementation cp --python-version 3.13 --abi cp313 --only-binary=:all: --target $packageRoot -r (Join-Path $repositoryRoot 'backend\aws\requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency packaging failed' }
Copy-Item -LiteralPath (Join-Path $repositoryRoot 'backend\aws\handler.py') -Destination $packageRoot
$packagePath = Join-Path $buildRoot 'lambda.zip'
$zipScript = @'
import pathlib
import sys
import zipfile

root = pathlib.Path(sys.argv[1])
with zipfile.ZipFile(sys.argv[2], "w", zipfile.ZIP_DEFLATED) as archive:
    for path in root.rglob("*"):
        if path.is_file():
            archive.write(path, path.relative_to(root))
'@
& $PythonExe -c $zipScript $packageRoot $packagePath
if ($LASTEXITCODE -ne 0) { throw 'ZIP packaging failed' }
$packageHash = (Get-FileHash -LiteralPath $packagePath -Algorithm SHA256).Hash.ToLowerInvariant()
$artifactKey = "packages/$packageHash.zip"

& $AwsExe s3api head-bucket --bucket $artifactBucket --profile $Profile --region $Region 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Invoke-Aws -Arguments @('s3api', 'create-bucket', '--bucket', $artifactBucket, '--create-bucket-configuration', "LocationConstraint=$Region") | Out-Null
}
Invoke-Aws -Arguments @('s3api', 'put-public-access-block', '--bucket', $artifactBucket, '--public-access-block-configuration', 'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true') | Out-Null
Invoke-Aws -Arguments @('s3', 'cp', $packagePath, "s3://$artifactBucket/$artifactKey", '--only-show-errors') | Out-Null

Write-Output "Deploying stack $StackName in $Region"
$templatePath = Join-Path $PSScriptRoot 'template.yaml'
Invoke-Aws -Arguments @(
    'cloudformation', 'deploy', '--template-file', $templatePath,
    '--stack-name', $StackName, '--capabilities', 'CAPABILITY_IAM',
    '--parameter-overrides', "ArtifactBucket=$artifactBucket", "ArtifactKey=$artifactKey",
    "UploadBucketName=$uploadBucket", "ResultBucketName=$resultBucket",
    '--no-fail-on-empty-changeset'
) | Write-Output

$stack = Invoke-Aws -Arguments @('cloudformation', 'describe-stacks', '--stack-name', $StackName, '--output', 'json') | ConvertFrom-Json
$outputs = @{}
foreach ($output in $stack.Stacks[0].Outputs) { $outputs[$output.OutputKey] = $output.OutputValue }
$deployment = [ordered]@{
    Profile = $Profile
    Region = $Region
    AccountId = $accountId
    StackName = $StackName
    ApiBaseUrl = $outputs.ApiBaseUrl
    UploadBucket = $outputs.UploadBucket
    ResultBucket = $outputs.ResultBucket
    ResizeFunction = $outputs.ResizeFunction
    DashboardName = $outputs.DashboardName
    WebsiteBucket = $outputs.WebsiteBucket
    WebsiteDistribution = $outputs.WebsiteDistribution
    WebsiteUrl = $outputs.WebsiteUrl
    ArtifactBucket = $artifactBucket
    ArtifactKey = $artifactKey
}
$deployment | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $PSScriptRoot 'deployment.json') -Encoding utf8
('VITE_API_BASE_URL=' + $outputs.ApiBaseUrl) | Set-Content -LiteralPath (Join-Path $repositoryRoot 'frontend\.env.local') -Encoding utf8
Write-Output ('API ready at ' + $outputs.ApiBaseUrl)

Write-Output 'Building and publishing the frontend'
$frontendRoot = Join-Path $repositoryRoot 'frontend'
Push-Location $frontendRoot
try {
    & $NodeExe 'node_modules/typescript/bin/tsc' -b
    if ($LASTEXITCODE -ne 0) { throw 'TypeScript build failed' }
    & $NodeExe 'node_modules/vite/bin/vite.js' build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
} finally {
    Pop-Location
}
Invoke-Aws -Arguments @('s3', 'sync', (Join-Path $frontendRoot 'dist'), ('s3://' + $outputs.WebsiteBucket), '--cache-control', 'public,max-age=300', '--only-show-errors') | Out-Null
Invoke-Aws -Arguments @('s3', 'cp', (Join-Path $frontendRoot 'dist\index.html'), ('s3://' + $outputs.WebsiteBucket + '/index.html'), '--content-type', 'text/html; charset=utf-8', '--cache-control', 'no-cache', '--only-show-errors') | Out-Null
Invoke-Aws -Arguments @('cloudfront', 'create-invalidation', '--distribution-id', $outputs.WebsiteDistribution, '--paths', '/*') | Out-Null
Write-Output ('Website ready at ' + $outputs.WebsiteUrl)
