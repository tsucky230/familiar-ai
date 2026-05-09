# familiar-ai 起動ガイド（個人環境向け）

このドキュメントは、familiar-aiを **macOS** でローカル運用するための実践的なセットアップ手順です。  
GUI・音声入力・OllamaローカルLLM・認証情報の安全な管理について記載しています。

---

## 目次

- [familiar-ai 起動ガイド（個人環境向け）](#familiar-ai-起動ガイド個人環境向け)
  - [目次](#目次)
  - [前提条件](#前提条件)
  - [インストール](#インストール)
  - [起動方法](#起動方法)
    - [Claude API で起動（クラウド）](#claude-api-で起動クラウド)
    - [Ollama で起動（ローカル LLM）](#ollama-で起動ローカル-llm)
      - [仕組み](#仕組み)
      - [Claude に戻したい場合](#claude-に戻したい場合)
  - [認証情報の管理（macOS Keychain）](#認証情報の管理macos-keychain)
    - [保存](#保存)
    - [確認・削除](#確認削除)
    - [しくみ](#しくみ)
  - [.env 設定リファレンス](#env-設定リファレンス)
    - [LLM バックエンド](#llm-バックエンド)
    - [エージェント](#エージェント)
    - [音声合成（TTS）](#音声合成tts)
    - [音声認識（STT）](#音声認識stt)
    - [カメラ](#カメラ)
  - [音声 I/O](#音声-io)
    - [音声合成（ TTS ）](#音声合成-tts-)
    - [音声認識 （STT）](#音声認識-stt)
  - [GUI の使い方](#gui-の使い方)
    - [主なボタン](#主なボタン)
  - [トラブルシューティング](#トラブルシューティング)
    - [音声が出ない](#音声が出ない)
    - [音声入力が認識されない](#音声入力が認識されない)
    - [Ollama が起動しない](#ollama-が起動しない)
    - [API キーが効かない（Claude 起動時）](#api-キーが効かないclaude-起動時)
    - [TUI で起動したい場合](#tui-で起動したい場合)
  - [ファイル構成（重要なもの）](#ファイル構成重要なもの)

---

## 前提条件

| 必須 | バージョン |
| ------ | --------- |
| Python | 3.10 以上 |
| [uv](https://docs.astral.sh/uv/) | 最新 |
| macOS | Sonoma 以降推奨 |

音声機能を使う場合は追加で必要：

- **TTS**: macOS標準（追加インストール不要）
- **STT**: `faster-whisper`（依存に含まれる）、マイクへのアクセス権限

Ollamaを使う場合：

- [Ollama](https://ollama.ai) インストール済み

---

## インストール

```bash
git clone <リポジトリURL>
cd familiar-ai
uv sync --all-extras
```

初回はHuggingFaceからモデルが自動ダウンロードされます（STT用Whisperモデル）。

---

## 起動方法

### Claude API で起動（クラウド）

```bash
uv run familiar --gui
```

必要な設定：

```bash
# Anthropic API キーを macOS Keychain に保存（初回のみ）
uv run familiar-ai secret set API_KEY
```

`.env` の `PLATFORM=anthropic` のまま起動します。

---

### Ollama で起動（ローカル LLM）

```bash
./run-gui-ollama.sh
```

`run-gui-ollama.sh` が以下を自動で行います：

1. Ollamaがインストールされているか確認
2. Ollamaサーバーが起動していなければ自動起動
3. `PLATFORM=openai`・`TOOLS_MODE=prompt` などを設定してアプリを起動

モデルは事前に `ollama pull` しておいてください。起動時の自動pullは行いません。

使用するモデルを指定する場合：

```bash
OLLAMA_MODEL=qwen2.5:7b ./run-gui-ollama.sh
```

デフォルトは `qwen2.5:7b` です（変更は [run-gui-ollama.sh:10](run-gui-ollama.sh#L10)）。

利用可能なモデルを確認：

```bash
ollama list
```

#### 仕組み

OllamaはOpenAI互換API（`http://localhost:11434/v1`）を提供します。  
`run-gui-ollama.sh` が次の環境変数をエクスポートし、`.env` の設定より優先させます：

| 変数 | 値 |
| ------ | ----- |
| `PLATFORM` | `openai` |
| `MODEL` | `qwen2.5:7b`（`OLLAMA_MODEL` で変更可） |
| `BASE_URL` | `http://localhost:11434/v1` |
| `API_KEY` | `ollama`（認証不要のためダミー値） |
| `TOOLS_MODE` | `prompt`（ローカル LLM はプロンプト注入方式） |

> **注意**: ローカル LLM はツール呼び出しをプロンプト埋め込み方式（`TOOLS_MODE=prompt`）で処理します。  
> Claude に比べてツール精度が下がる場合があります。

#### Claude に戻したい場合

```bash
./run-gui.sh
```

---

## 認証情報の管理（macOS Keychain）

APIキーやパスワードは `.env` に平文で書かず、**macOS Keychain** に保存します。

### 保存

```bash
# Anthropic API キー
uv run familiar-ai secret set API_KEY

# カメラのパスワード
uv run familiar-ai secret set CAMERA_PASSWORD

# その他の対応キー
uv run familiar-ai secret set ELEVENLABS_API_KEY
```

入力は非表示（`getpass`）で処理されます。

### 確認・削除

```bash
# 何が保存されているか確認
uv run familiar-ai secret list

# 削除
uv run familiar-ai secret delete API_KEY

# 値を表示（取り扱い注意）
uv run familiar-ai secret get API_KEY
```

### しくみ

1. `load_dotenv()` で `.env` を読み込む（シェル変数より低優先）
2. `inject_keychain_secrets()` が呼ばれ、空または未設定の機密キーをKeychainの値で補完
3. 以降のコードは通常どおり `os.environ.get()` で読む

`.env` に機密値を書く必要はありません。

---

## .env 設定リファレンス

設定ファイルは `<プロジェクトルート>/.env` です。

### LLM バックエンド

| キー | 説明 | 例 |
| ------ | ------ | ----- |
| `PLATFORM` | バックエンド種別 | `anthropic` / `openai` / `gemini` / `cli` |
| `MODEL` | モデル名（省略時はバックエンドのデフォルト） | `claude-sonnet-4-6` / `llama3.2-vision:11b` |
| `BASE_URL` | OpenAI 互換エンドポイント（`PLATFORM=openai` 時） | `http://localhost:11434/v1` |
| `TOOLS_MODE` | ツール呼び出し方式 | `native`（OpenAI/Claude）/ `prompt`（ローカル LLM） |
| `THINKING_MODE` | 思考モード（Anthropic のみ） | `auto` / `adaptive` / `disabled` |

### エージェント

| キー | 説明 | 例 |
| ------ | ------ | ----- |
| `AGENT_NAME` | エージェントの名前 | `Emmy` |
| `COMPANION_NAME` | 相手（ユーザー）の名前 | `フミオ` |
| `FAMILIAR_AUTO_SAY` | 自発的に発話するか | `true` / `false` |
| `FAMILIAR_AUTO_DESIRE` | 自律欲求の強さ | `small` / `medium` / `large` |

### 音声合成（TTS）

| キー | 説明 | 例 |
| ------ | ------ | ----- |
| `TTS_OUTPUT` | 出力先 | `local`（Mac スピーカー）/ `remote` / `both` |
| `TTS_PROVIDER` | TTS バックエンド | `macos`（デフォルト）/ `voicevox` / `elevenlabs` |
| `SAY_VOICE` | macOS `say` の音声（`macos` のみ） | `Kyoko (Enhanced)` |
| `SAY_RATE` | 読み上げ速度（`macos` のみ） | `160` |
| `VOICEVOX_URL` | VOICEVOX API URL（`voicevox` のみ） | `http://localhost:50021` |
| `VOICEVOX_SPEAKER` | VOICEVOX スピーカー ID（`voicevox` のみ） | `1`（四国めたん）/ `3`（ずんだもん） |

### 音声認識（STT）

| キー | 説明 | 例 |
| ------ | ------ | ----- |
| `WHISPER_MODEL` | faster-whisper のモデルサイズ | `small` / `base` / `medium` |
| `STT_LANGUAGE` | 認識言語 | `ja` / `en` |
| `REALTIME_STT` | ElevenLabs Realtime STT の有効化 | `false`（API キーがなければ無効化推奨） |

### カメラ

| キー | 説明 | 例 |
| ------ | ------ | ----- |
| `CAMERA_HOST` | カメラの IP アドレス | `192.168.1.100` |
| `CAMERA_USERNAME` | カメラのユーザー名 | `admin` |
| `CAMERA_PASSWORD` | カメラのパスワード（Keychain 推奨） | — |

---

## 音声 I/O

### 音声合成（ TTS ）

`TTS_PROVIDER` で音声バックエンドを切り替えられます。

| `TTS_PROVIDER` | バックエンド | 特徴 |
| -------------- | ------------ | ---- |
| `macos`（デフォルト） | macOS `say` コマンド | 追加インストール不要 |
| `voicevox` | VOICEVOX ローカル API | 日本語特化・高品質・無料 |
| `elevenlabs` | ElevenLabs API | APIキー必要 |

---

#### macOS say（デフォルト）

**音声一覧を確認**:

```bash
say -v '?' | grep ja_JP
```

出力例：

```text
Kyoko               ja_JP
Kyoko (Enhanced)    ja_JP   ← 推奨（Neural TTS）
Eddy (日本語（日本）) ja_JP
```

**`.env` で設定**:

```text
TTS_PROVIDER=macos
SAY_VOICE=Kyoko (Enhanced)
SAY_RATE=160
```

**抑揚・発音を細かく制御したい場合**（`say` インラインコマンド）:

| コマンド | 効果 |
| ---------- | ------ |
| `[[rate 130]]テキスト` | その場所から速度変更 |
| `[[pbas +10]]テキスト[[pbas -10]]` | ピッチを上げる |
| `[[emph +]]テキスト[[emph -]]` | 強調 |
| `[[slnc 300]]` | 300ms の無音ポーズ |

例：名前の発音を調整する場合、エージェントの発話テキストに `フ[[slnc 100]]ミオさん` のように埋め込む。

---

#### VOICEVOX（高品質日本語TTS）

[VOICEVOX](https://voicevox.hiroshiba.jp/) は日本語特化のローカルTTSエンジンです。APIキー不要で商用利用可能なキャラクターボイスが使えます。

**セットアップ**:

1. [VOICEVOX公式サイト](https://voicevox.hiroshiba.jp/) からアプリをダウンロード・起動
2. アプリが起動していれば `http://localhost:50021` でAPIが利用可能

**スピーカーID確認**:

```bash
curl -s http://localhost:50021/speakers | python3 -c "
import json, sys
for s in json.load(sys.stdin):
    for st in s['styles']:
        print(f\"{st['id']:3d}  {s['name']} ({st['name']})\")
"
```

主なスピーカー（IDは環境により異なる場合があります）：

| ID | 名前 |
| -- | ---- |
| 2 | 四国めたん（ノーマル） |
| 3 | ずんだもん（ノーマル） |
| 8 | 春日部つむぎ |
| 13 | 青山龍星 |

**`.env` で設定**:

```text
TTS_PROVIDER=voicevox
VOICEVOX_URL=http://localhost:50021
VOICEVOX_SPEAKER=3
```

---

### 音声認識 （STT）

[faster-whisper](https://github.com/SYSTRAN/faster-whisper) によるローカル文字起こしです。  
APIキーは不要です。

**GUI での使い方**:

1. チャット入力欄の左にある `🎙` ボタンをクリック → 録音開始（`⏹` に変わる）
2. 話す
3. `⏹` をもう一度クリック → 文字起こしして自動送信

**モデルの選択**（`.env`）:

| モデル | 速度 | 日本語精度 | サイズ |
| -------- | ------ | ----------- | -------- |
| `tiny` | 最速 | 低 | 75 MB |
| `base` | 速い | やや低 | 145 MB |
| `small` | 普通 | 良好 ← **推奨** | 466 MB |
| `medium` | 遅い | 高 | 1.5 GB |

```text
WHISPER_MODEL=small
```

**接続テスト**: GUIの「Test STT」ボタンでモデルのロード確認ができます。

---

## GUI の使い方

```bash
# Claude API
./run-gui.sh

# Ollama
./run-gui-ollama.sh
```

### 主なボタン

| ボタン | 機能 |
| -------- | ------ |
| `🎙` | 音声入力（クリックで録音開始／停止） |
| `⬆` | テキスト送信（Enter でも可） |
| `■` | エージェントの返答をキャンセル |
| `↻ STT` | ElevenLabs Realtime STT を再起動 |
| `Test API` | LLM バックエンドへの接続テスト |
| `Test STT` | STT（faster-whisper）の動作確認 |
| `⚙ Settings` | 設定ダイアログ |

---

## トラブルシューティング

### 音声が出ない

1. `.env` に `TTS_OUTPUT=local` が設定されているか確認
2. `SAY_VOICE` に指定した音声がmacOSにインストールされているか確認:

   ```bash
   say -v '?' | grep -F "Kyoko (Enhanced)"
   ```

3. ターミナルから直接テスト:

   ```bash
   say -v "Kyoko (Enhanced)" "テストです"
   ```

### 音声入力が認識されない

1. macOSのマイク権限を確認（システム設定 → プライバシーとセキュリティ → マイク）
2. 入力レベルの確認:

   ```bash
   uv run python -c "
   import sounddevice as sd, numpy as np, time
   sr = 48000
   with sd.InputStream(samplerate=sr, channels=1, dtype='float32') as s:
       for _ in range(30):
           c, _ = s.read(1024)
           print('#' * int(np.sqrt(np.mean(c**2)) * 500))
           time.sleep(0.1)
   "
   ```

3. `WHISPER_MODEL=small` 以上を使用（`base` は日本語精度が低い）

### Ollama が起動しない

```bash
# 手動で起動して確認
ollama serve

# API が応答するか確認
curl http://localhost:11434/api/version

# ログ確認
cat /tmp/ollama-server.log
```

### API キーが効かない（Claude 起動時）

```bash
# Keychain に保存されているか確認
uv run familiar-ai secret list

# 再保存
uv run familiar-ai secret set API_KEY
```

### TUI で起動したい場合

```bash
uv run familiar
```

音声入力は `Ctrl+T` で録音開始／停止。

---

## ファイル構成（重要なもの）

```text
familiar-ai/
├── .env                  # 設定ファイル（機密値は書かない）
├── run-gui.sh            # Claude API で GUI 起動するスクリプト
├── run-gui-ollama.sh     # Ollama (ローカル LLM) で GUI 起動するスクリプト
├── src/familiar_agent/
│   ├── secrets.py        # macOS Keychain 連携
│   ├── bootstrap.py      # 起動時の環境変数読み込み
│   ├── config.py         # 設定クラス
│   ├── tools/
│   │   ├── tts.py        # 音声合成（macOS say / ElevenLabs）
│   │   └── stt.py        # 音声認識（faster-whisper）
│   └── gui.py            # GUI（PySide6）
└── ~/.familiar_ai/
    ├── observations.db   # 記憶 DB
    └── mental_state.jsonl
```
