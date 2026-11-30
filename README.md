# BiliNote 懒猫微服适配器

包名沿用商店登记的 `cloud.lzaycat.app.bilinote`。入口沿用 `bilinotev2`，浏览器里的历史记录仍使用同一站点来源。

每天北京时间 13:31 检查 [BiliNote 稳定标签](https://github.com/JefferyHcool/BiliNote/releases)。在 Actions → Update BiliNote for LazyCat → Run workflow 中，勾选「仅检查版本」预览，取消勾选执行正式更新。共享工作流读取组织提供的 `LZC_API_TOKEN`，按版本解析上游 amd64 镜像、转存到懒猫官方仓库、通过升级测试后打包送审，并把 LPK 附到 GitHub Release。

## 从商店 2.0.0 升级

升级前请备份整个应用数据目录。数据库仍为 `/lzcapp/var/bili_note.db`，笔记、截图、Cookie、上传、模型与向量索引沿用旧目录。请在原站点和原浏览器中打开以继续使用浏览器保存的历史。

商店 2.0.0 自带的 FunASR 在上游镜像中已无对应引擎。首次升级保留模型大小，将原配置逐字节备份到 `/lzcapp/var/config/transcriber.pre-faster-whisper.json`，随后仅将 `transcriber_type` 改为 `fast-whisper`。第一次使用本地转写时，请在「设置 → 音频转写配置」下载所选的 Whisper 模型。升级后首次打开时，适配器会将旧浏览器和旧服务端的历史笔记合并到 IndexedDB。相同任务保留新版已有内容，原浏览器数据保留。其他引擎使用原配置。旧 FunASR 缓存保存在原处。

回退时先停应用并恢复升级前的完整数据备份。如果只需在旧版恢复转写设置，将上述备份复制回同目录的 `transcriber.json`。遇到配置损坏或备份冲突，启动会报错以保留原文件。

## 验证

`python3 -B -m unittest discover -s tests -v` 验证配置迁移。安装 Docker、Chrome、Node.js（含 npm）和 PyYAML 后可运行 `python3 -B scripts/test-upgrade.py`，也可用 `--baseline /path/to/old.lpk` 复用已下载的商店旧包。脚本验证旧包 SHA-256，从包中加载原始镜像，在隔离卷写入数据，然后以候选镜像启动、重启并通过 HTTP 复核。同一 Chrome 配置跨版本打开应用，核对旧浏览器和旧服务端笔记的标题、Markdown 正文。若浏览器仍显示旧前端，刷新一次即可。测试使用虚构的供应商和 Cookie。
