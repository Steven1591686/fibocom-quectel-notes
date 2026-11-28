# mifi-api.ps1 — FM650CN 6677 WebUI 命令行工具
#
# 用途：通过 WebUI 的 REST API 在模组上执行 shell 命令（root），
#       适合 adb 不稳定、或只用网口连接的场景。
#
# 用法：
#   powershell -File mifi-api.ps1 "ip -4 addr show"
#   powershell -File mifi-api.ps1 "ps | grep dnsmasq"
#   powershell -File mifi-api.ps1 -Base http://192.168.225.1:6677 -Password admin
#   powershell -File mifi-api.ps1            # 只测登录，打印 token
#
# 注意：
#   * 后台 HTTP 服务是单线程的（mongoose）。命令里如果启动常驻后台进程，
#     必须把它输出重定向（> /dev/null 2>&1 &），否则会占死输出管道、整个后台失联。
#   * 命令内容不要用 bash 化的写法（模组上是 busybox sh）。
#   * 可用接口：POST /api/auth/login {password} -> {token}
#               POST /api/shell {command}      -> {Code, Error, Data}
#               GET/POST /api/plugins, /api/usb/mode 等
#
param(
  [Parameter(Position=0)][string]$Command,
  [string]$Base = 'http://192.168.225.1:6677',
  [string]$Password = 'admin'
)

function Post-Json($url, $json, $token) {
  $params = @{
    Uri             = $url
    Method          = 'POST'
    Body            = [System.Text.Encoding]::UTF8.GetBytes($json)
    ContentType     = 'application/json; charset=utf-8'
    UseBasicParsing = $true
    TimeoutSec      = 45
  }
  if ($token) { $params.Headers = @{ Authorization = "Bearer $token" } }
  try {
    return (Invoke-WebRequest @params).Content
  } catch {
    $resp = $_.Exception.Response
    if ($resp) { return "HTTP_ERR_" + [int]$resp.StatusCode }
    return "ERR_" + $_.Exception.Message
  }
}

# 1) 登录取 token
$login = Post-Json "$Base/api/auth/login" ('{"password":"' + $Password + '"}') $null
if ($login -match '"token"\s*:\s*"([^"]+)"') {
  $token = $Matches[1]
} else {
  Write-Host "[登录失败] $login"
  exit 1
}

if (-not $Command) {
  Write-Host "[OK] token=$token"
  exit 0
}

# 2) 执行命令
$body = '{"command":' + (ConvertTo-Json $Command -Compress) + '}'
$out  = Post-Json "$Base/api/shell" $body $token

# 3) 解析 {"Code":0,"Error":"","Data":"..."}
try {
  $obj = $out | ConvertFrom-Json
  if ($null -ne $obj.Data) {
    Write-Host $obj.Data
    if ($obj.Code -ne 0) { exit 1 } else { exit 0 }
  }
  Write-Host $out
} catch {
  Write-Host $out
}
