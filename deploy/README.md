# 阿里云 ECS 部署

适用于已安装 Docker Engine 和 Compose v2 的 Linux ECS。将项目解包到独立目录，在该目录运行 `sh deploy/start.sh`。首次启动生成独立数据库口令，迁移 PostgreSQL 并导入教学种子。重启沿用命名卷 classroom_data。服务器上的 deploy/server.env 应与数据库一起备份。

默认 Web 入口为服务器本机 127.0.0.1:18080，API 和 PostgreSQL 仅在容器网络内提供服务。若端口已用，在 server.env 中设置 CLASSROOM_PORT。可通过 SSH 转发到个人电脑，例如 `ssh -L 18080:127.0.0.1:18080 用户名@101.200.147.98`，随后访问 http://127.0.0.1:18080 。正式公网入口可由服务器现有 HTTPS 反向代理接入。

可在服务器的 server.env 中配置 LLM_BASE_URL、LLM_MODEL 和 LLM_API_KEY，再次运行启动脚本使容器载入配置。默认提供本地教学模式。当前教师注册直接授予教师权限，公开注册范围需要与教学使用场景匹配。

启动后运行 `curl -fsS http://127.0.0.1:18080/api/v1/health/ready` 核验数据库，然后通过浏览器验证注册、登录及课堂操作。

## 101.200.147.98 的实际运行方式

这台 Ubuntu 主机采用 systemd 单进程部署。静态前端和 FastAPI 由同一个本地端口 18080 提供，PostgreSQL 通过本机套接字为独立系统用户 nwuplclass 提供名为 nwuplclass 的数据库。应用目录为 /opt/nwupl-classroom/app，Python 环境位于相邻的 env 目录。

- 在开发电脑重新建立访问通道时，从项目根目录运行 `powershell -ExecutionPolicy Bypass -File deploy/connect-ecs.ps1`，然后打开 http://127.0.0.1:18080/ 。若现有隧道仍在运行，直接打开链接即可。
- 在服务器查看状态用 `systemctl status nwupl-classroom`，查看日志用 `sudo journalctl -u nwupl-classroom -n 60`。
- 如需启用远程模型，可通过服务器权限为 600 的 /etc/nwupl-classroom.env 设置 LLM_API_KEY、LLM_BASE_URL、LLM_MODEL，再执行 `sudo systemctl restart nwupl-classroom`。
- 数据备份可用 `sudo -u postgres pg_dump -Fc nwuplclass > classroom.dump`，请将备份保存在受控位置。
