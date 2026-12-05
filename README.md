# grok-commit

`grok-commit` is a small developer CLI. It asks the Grok API for three things:

1. A [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/) message for the current diff.
2. A plain-language explanation of that diff, or of one file.
3. A short answer to a question about the working tree.

It prints text and exits. It does **not** run `git commit`, `git add`, or `git push`.

The package name is `grok-commit`.

## Install

Requires Python 3.10+ and `git`.

```bash
git clone https://github.com/KinGzGOD/grok-commit1-.git
cd grok-commit1-
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
grok-commit --help
```

## API key

The client reads the key only from the `XAI_API_KEY` environment variable.

1. Create an account at the xAI console: <https://console.x.ai>
2. Open the API Keys page and create a key: <https://console.x.ai/team/default/api-keys>
3. Export it in the shell you use for git:

```bash
export XAI_API_KEY="your_api_key"
```

`.env.example` shows the variable name. Copy it to a private `.env` if you want, then `set -a && source .env && set +a`. Do not commit a real key. `.env` is gitignored.

## Examples

From a repository with something staged (`git add`), print a commit message:

```bash
grok-commit
grok-commit --staged
```

Nothing staged yet? The same command uses unstaged tracked edits and new files.

```bash
grok-commit explain
grok-commit explain --file src/grok_commit/cli.py
grok-commit ask "What does this change risk?"
```

`--unstaged` forces the working tree even when the index already has changes. When both exist, the default is the staged diff (what a commit would contain) and a note on stderr points at `--unstaged`.

You can pass the printed message to git yourself:

```bash
git commit -m "$(grok-commit --staged)"
```

That `git commit` is yours. This tool never runs it.

## What is sent

The CLI calls the official Responses API, the same way as the [xAI quickstart](https://docs.x.ai/developers/quickstart):

| | |
| --- | --- |
| Endpoint | `POST https://api.x.ai/v1/responses` |
| Auth | `Authorization: Bearer $XAI_API_KEY` |
| Model | `grok-4.7` (override with `--model`) |
| Storage | `store: false`, so the diff is not kept for later retrieval |

`grok-4.7` is the model the [model docs](https://docs.x.ai/developers/models) recommend for code. Request shape and `store: false` are documented in the [text generation guide](https://docs.x.ai/developers/model-capabilities/text/generate-text).

Files named `.env` (except `.env.example`), private keys, and binary files are left out of the prompt. Diffs and file text are capped at 100,000 characters. The default HTTP timeout is 180 seconds because reasoning models can take a while (`--timeout` changes it).

## Tests

No API key and no network:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

MIT. See [LICENSE](LICENSE).

## 繁體中文

### 安裝

需要 Python 3.10 以上與 `git`。

```bash
git clone https://github.com/KinGzGOD/grok-commit1-.git
cd grok-commit1-
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### 取得 API 金鑰

金鑰只從環境變數 `XAI_API_KEY` 讀取。

1. 到官方 xAI 主控台註冊並登入：<https://console.x.ai>
2. 開啟 API Keys 頁面建立金鑰：<https://console.x.ai/team/default/api-keys>
3. 在要用來執行 git 的那個 shell 匯出金鑰，不要把真的金鑰提交進 git：

```bash
export XAI_API_KEY="your_api_key"
```

### 範例指令

```bash
grok-commit --help
grok-commit
grok-commit --staged
grok-commit explain
grok-commit explain --file src/grok_commit/cli.py
grok-commit ask "這次改動在做什麼？"
```

這個工具只會把訊息印在終端機上，不會執行 `git commit`。若要自己提交，可以：

```bash
git commit -m "$(grok-commit --staged)"
```
