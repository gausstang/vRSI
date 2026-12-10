# 中心节点：在一个页面上看多个 RSI 过程

[English](../center.md) · **简体中文** · [日本語](../ja/center.md) · [한국어](../ko/center.md) · [Español](../es/center.md) · [Deutsch](../de/center.md) · [Français](../fr/center.md)

一个面板显示一个存储。要同时监控多个 RSI 过程，每台机器保留自己的面板（**分节点**），并把数字发给**中心节点**。中心节点是一个单独的程序，有自己的页面。中心只显示数字，记录、产物和日志不会离开分节点。

## 1. 分节点发送什么

只有一张表，就是 `vrsi metrics` 打印的那张，两个页面导出的 CSV 也是它（格式 `vrsi-metrics/1`）：

```
store,snapshot,run,template,stage,metric,field,value,of
01a25545-8bc1-751a-970b-ed3106b7af55,54,,,,verified,,1,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,count,,120,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,latest,loss,0.41,120
```

* `store` 是存储的随机标识，`snapshot` 是已读取的记录数。
* 第一行说明存储是否通过校验（`verified`：1 或 0）。
* 用[模板](templates.md)设置的运行，每个环节有一行 `count`，模板的每个数值块有一行（某个数字字段的 `latest`、`mean`、`min`、`max`、`sum`；`of` 表示有多少条记录带这个字段）。其他运行按记录类型各有一行 `count`。
* 格式里没有别的内容。中心逐格严格检查：该是数字的必须是数字，指标必须在上面的列表里，名称最长 128 个字符且不含控制字符。日志行、多出的列或更长的文本会被整体拒绝。

**名称会离开分节点**：运行、模板、环节和字段的名称按原样发送。不要在这些名称里写个人数据。

```bash
vrsi metrics ./store --out metrics.csv           # the same table from the command line
```

## 2. 配置

中心节点和发送程序是一个独立的包 `vrsi-center`，命令也叫 `vrsi-center`。在中心节点所在的机器上，以及每个要发送的分节点上安装它。`vrsi` 本身没有任何对本机以外监听或连接其他机器的代码；没有安装 `vrsi-center` 的机器什么也发不出去。

```bash
python -m pip install vrsi-center                # brings vrsi in the same version
```

两端各自生成密钥和证书，并把证书交给对方。`vrsi-center cert` 需要可选依赖（`pip install "vrsi[crypto]"`）；没有它时，命令会打印等价的 `openssl` 命令。也可以使用你们自己工具签发的证书，只要密钥是椭圆曲线类型（P-256 或 Ed25519）。

```bash
# on the machine or in the container of the centre
vrsi-center cert center --out /srv/vrsi-center          # center.key (stays here) and center.pem
mkdir /srv/vrsi-center/nodes

# on every sub-node
vrsi-center cert gpu-box-1 --out ~/.vrsi-link           # gpu-box-1.key (stays here) and gpu-box-1.pem

# exchange the .pem files (they are not secret):
#   gpu-box-1.pem  ->  centre:   /srv/vrsi-center/nodes/gpu-box-1.pem
#   center.pem     ->  sub-node: ~/.vrsi-link/center.pem
```

启动中心节点。它默认监听本机所有地址（用 `--host` 指定其中一个），因为接收其他机器的数据正是它的用途。`nodes/` 里的文件名就是页面上显示的名称；增加或移除分节点需要重启。

```bash
vrsi-center serve /srv/vrsi-center --port 8766         # https://<address of the centre>:8766/
```

在分节点上启动上行发送。它是一个独立的进程，不启动就不发送，而且只发往你给出的地址。

```bash
vrsi-center uplink ./store --center centre.example:8766 \
    --cert ~/.vrsi-link/gpu-box-1.pem --key ~/.vrsi-link/gpu-box-1.key \
    --center-cert ~/.vrsi-link/center.pem        # every 30 s; --interval N, --once
vrsi serve ./store                               # the sub-node's own dashboard, as before
```

## 3. 登录

两个页面都需要登录：分节点面板（`vrsi serve`）和中心节点。

* 新面板的初始用户名是 `admin`，密码是 `admin`。请在页面底部的“账户”里**把两者都改掉**。修改之前，页面和启动输出都会显示警告；默认登录仍然可以一直使用。
* 密码不落盘。文件里每个用户只有随机盐和 scrypt 哈希（N=2^15，r=8，p=1）：分节点是 `<store>/keys/dashboard-users.json`，中心是 `<directory>/center-users.json`，仅所有者可读。
* 密码错误按“用户名 + 来源地址”计数：一分钟内错五次，这一对被锁定一分钟，所以别人输错密码不会把你从你自己的地址锁在外面。同一时刻最多进行两次密码校验；此时再来的登录会得到 `429`，重试即可。
* 登录状态是一个会话 Cookie（`HttpOnly`、`SameSite=Strict`，中心还带 `Secure`），有效期 8 小时，服务重启后失效。修改用户名或密码会结束其他所有会话。
* 忘记密码：停止服务，删除用户文件，再启动。登录恢复为 `admin` / `admin`。

## 4. 加密链路

* 只用 TLS 1.3，由 Python 标准库实现。更早的版本和明文 HTTP 得不到任何应答。
* 不用证书机构，也不看主机名：每一端只接受交给它的那一个证书文件（证书固定）。分节点核对中心的证书，中心核对分节点的证书。
* 带 RSA 密钥的证书在启动时被拒绝。
* 中心的页面使用同一张证书。浏览器不认识它，会显示警告，除非你把 `center.pem` 导入为受信任证书，或者把中心放在你们自己的反向代理后面。
* 中心节点启动时会打印自己证书的 SHA-256 指纹。在接受浏览器的警告之前，请把它和浏览器显示的指纹核对一遍；否则你和中心之间的人可能读到你的密码。
* 私钥以明文存放在磁盘上，仅所有者可读。在 Windows 上文件权限位不起作用：请用文件夹的访问权限来保护。`vrsi-center cert` 生成的证书有效期五年。
* 要撤销一个分节点，删除它在 `nodes/` 里的文件并重启中心节点。

## 5. 不能在同一个容器里

中心节点不能和分节点在同一个容器里。程序能看到的部分由两项检查保证：`vrsi-center uplink` 拒绝指向本机（回环地址）的中心地址；中心拒绝发送方地址是回环地址或中心自身地址的表，这恰好是两者处在同一个网络命名空间时的情况。同一台宿主机上的两个容器地址不同，可以通过。 这项检查比较的是地址，只能尽力而为：使用宿主机网络的另一个容器虽然不是同一个容器也会被拒绝；地址在途中被改写（NAT）的发送方即使在同一个容器里也可能通过。两者分开部署，最终要靠你们的部署方式来保证。

## 6. 导出

两个页面都只有一种导出：“导出指标（CSV）”，就是上面那张表（中心多出 `node` 和 `received` 两列）。页面和链路都拿不到记录或 JSONL。分节点本机命令行上的 `vrsi export` 不变；它用来把数据送进你们自己的数据系统，需要能直接访问存储本身。 在导出的文件里，以 `=`、`+`、`-`、`@` 或制表符开头的名称前面会加一个单引号，这样电子表格程序不会把它当成公式。分节点发送的内容不变。

## 7. 限制

* 中心只保留每个存储最新的一张表（`<directory>/metrics/<node>/<store>.csv`），没有历史。删除某个节点的文件夹就清除了中心保存的它的全部数据。
* 中心页面每 5 秒重新读取一次；超过 2 分钟没有消息的存储会被标出。
* 中心只能看。它没有打开存储的代码，也没有办法向分节点发送任何东西。
* 目前在一台机器上测试，测试里替换了同容器检查；还没有在真实的多个容器或多台机器之间运行过。
* 中心节点同时最多处理 64 个连接，每个分节点最多保留 64 个存储，同一个存储的表最快每 5 秒接受一次（否则返回 `429`）。一张表最大 4 MiB、50,000 行。
