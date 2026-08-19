# 智能数据分析平台 - 环境诊断脚本
# 用法:  powershell -ExecutionPolicy Bypass -File diag.ps1
# 功能: 从 应用层->端口->容器->引擎->桌面进程 逐层排查"服务无法访问"问题

$ErrorActionPreference = 'SilentlyContinue'
$DOCKER = 'C:\Users\13309\AppData\Local\Programs\DockerDesktop\resources\bin\docker.exe'
$GREEN = 'Green'; $RED = 'Red'; $YELLOW = 'Yellow'

function Step($title) { Write-Host "`n===== $title =====" -ForegroundColor Cyan }
function Ok($msg)    { Write-Host "  [OK] $msg" -ForegroundColor $GREEN }
function Bad($msg)   { Write-Host "  [FAIL] $msg" -ForegroundColor $RED }
function Warn($msg)  { Write-Host "  [WARN] $msg" -ForegroundColor $YELLOW }

Write-Host "===== 智能数据分析平台 环境诊断 =====" -ForegroundColor Cyan
Write-Host (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')

# ---- ① 应用层: Web 是否可访问 ----
Step '① 应用层: Web 服务'
try {
    $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8000/health' -UseBasicParsing -TimeoutSec 8
    Ok "health 返回: $($r.Content)"
} catch {
    Bad "无法连接 http://127.0.0.1:8000/health"
}

# ---- ② 端口层: 8000/6379 是否在监听 ----
Step '② 端口层: 监听状态 (8000=Web, 6379=Redis)'
$ports = netstat -ano | Select-String 'LISTENING' | Select-String ':8000|:6379'
if ($ports) {
    $ports | ForEach-Object { $line = $_.ToString().Trim(); if ($line -match ':8000') { Ok "8000 在监听: $line" } elseif ($line -match ':6379') { Ok "6379 在监听: $line" } }
} else {
    Bad '8000/6379 均无 LISTENING -> 服务没起来(不是端口占用!)'
}

# ---- ③ 容器层: docker ps ----
Step '③ 容器层: Docker 容器'
if (Test-Path $DOCKER) {
    $ps = & $DOCKER ps -a --format "table {{.Names}}`t{{.Status}}`t{{.Ports}}" 2>&1 | Out-String
    if ($ps -match 'backend-web-1') {
        $ps.Trim() -split "`n" | ForEach-Object { if ($_ -match 'backend') { if ($_ -match 'Up') { Ok $_.Trim() } else { Bad $_.Trim() } } }
    } elseif ($ps -match 'error|cannot') {
        Bad "docker ps 失败: $(($ps -split "`n" | Select-String 'error|cannot|unable' | Select-Object -First 1))"
    } else {
        Bad '没有找到 backend-* 容器 -> 从未创建或已被删除'
    }
} else {
    Bad "未找到 docker.exe: $DOCKER"
}

# ---- ④ 引擎层: docker info ----
Step '④ 引擎层: Docker 引擎'
if (Test-Path $DOCKER) {
    $info = & $DOCKER info 2>&1 | Out-String
    if ($info -match 'Server Version') {
        Ok "引擎正常, Server $($info -match '(?m)Server Version: (.+)' | Out-Null; $Matches[1].Trim())"
    } else {
        Bad '引擎未就绪 -> 下一步检查 Docker Desktop 进程'
    }
} else {
    Bad 'docker.exe 不存在'
}

# ---- ⑤ 桌面层: Docker Desktop 进程 & WSL ----
Step '⑤ 桌面层: Docker Desktop 进程 + WSL'
$dd = Get-Process 'Docker Desktop' -ErrorAction SilentlyContinue
if ($dd) { Ok "Docker Desktop 运行中 (PID $($dd.Id -join ','))" } else { Bad 'Docker Desktop 未运行 -> 启动它: 开始菜单搜索 Docker Desktop' }
$wsl = wsl -l -v 2>&1 | Out-String
if ($wsl -match 'docker-desktop') { Warn "WSL 状态:`n$($wsl.Trim())" } else { Warn 'wsl 查询无结果(可能需要管理员)' }

# ---- 结论 ----
Write-Host "`n===== 诊断结论 =====" -ForegroundColor Cyan
Write-Host '如果 ②③④⑤ 任一层 FAIL, 修复该层即可; 全部 OK 而 ① FAIL, 再查防火墙/绑定地址。'
Write-Host '启动命令: 见 diag.ps1 同目录 README 或后端 docker-compose.yml'
Write-Host '完成。' -ForegroundColor Green
