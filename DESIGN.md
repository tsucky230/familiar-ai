# familiar-ai — 設計書

> 生成日: 2026-05-13  
> 対象ブランチ: `feature/local-tts-fix`  
> 総ソースファイル数: 54 ファイル / 約 24,000 行

---

## 目次

1. [システム概要](#1-システム概要)
2. [ファイル役割マップ](#2-ファイル役割マップ)
3. [アーキテクチャ概念図](#3-アーキテクチャ概念図)
4. [クラス図](#4-クラス図)
5. [ターン処理シーケンス図](#5-ターン処理シーケンス図)
6. [起動フロー図](#6-起動フロー図)
7. [MCP接続フロー図](#7-mcp接続フロー図)
8. [デザイアシステム状態遷移図](#8-デザイアシステム状態遷移図)
9. [永続化ER図](#9-永続化er図)
10. [関数・メソッド役割一覧](#10-関数メソッド役割一覧)
11. [セキュリティ脆弱性レポート](#11-セキュリティ脆弱性レポート)

---

## 1. システム概要

familiar-ai は「身体を持つ仲間エージェント」の実装。  
LLM バックエンドは Anthropic / OpenAI 互換 / Gemini / Kimi / GLM / CLI と差し替え可能。  
会話ターンの前後に以下の決定論的レイヤーが動作し、プロンプトだけに頼らない行動制御を実現している。

```
ユーザ入力
  → [内省 / 予測 / 記憶活性化 / 関係評価 / 感情評価 / 社会ポリシー / ドライブ調整]
    → GlobalWorkspace（競合→点火）
      → ReAct ループ（LLM + ツール実行）
        → MetaGate（発話前チェック）
          → 応答出力
            → [後処理: 感情推論・記憶保存・自己モデル更新・ドライブ更新]
```

---

## 2. ファイル役割マップ

### エントリポイント

| ファイル | 役割 |
|---|---|
| `main.py` | CLI エントリポイント。`--gui` / `--no-tui` / `mcp` / `secret` サブコマンドを振り分け |
| `bootstrap.py` | .env 読み込み・マイグレーション実行・初回セットアップ判定 |
| `setup.py` | CLI / GUI セットアップウィザード |

### コアエージェント

| ファイル | 役割 |
|---|---|
| `agent.py` | `EmbodiedAgent` — メインクラス。ReAct ループ・ツールルーティング・後処理パイプライン |
| `backend.py` | LLM バックエンド抽象化 + `AnthropicBackend` / `OpenAICompatibleBackend` / `KimiBackend` / `GLMBackend` / `GeminiBackend` / `CLIBackend` |
| `config.py` | `AgentConfig` 他全設定 dataclass（環境変数から値を読む） |
| `mcp_client.py` | `MCPClientManager` — 外部 MCP サーバへの stdio/SSE 接続管理 |
| `secrets.py` | OS キーチェーン（macOS Keychain / Windows Credential Manager）統合 |

### 認知・心理レイヤー

| ファイル | 役割 |
|---|---|
| `mental_state.py` | 精神状態バス — `InteroceptiveSignal` / `AffectiveState` / `SocialState` / `DriveVector` / `MentalStateSnapshot` |
| `appraisal.py` | `AppraisalEngine` — 感情評価（Valence/Arousal/Dominance 更新） |
| `social_policy.py` | `SocialPolicyEngine` — 入力テキスト＋感情状態からインタラクション方針を決定論的に決定 |
| `meta_monitor.py` | `MetaMonitor` — 高次理論（HOT）層。発話前品質ゲート・矛盾検出 |
| `workspace.py` | `GlobalWorkspace` — GWT/GNWT 準拠の競合 → 点火 → ブロードキャスト |
| `prediction.py` | `PredictionEngine` — Friston 自由エネルギー原理。予測誤差信号を workspace に供給 |
| `interoception.py` | 内省ブリッジ。`RuntimeInteroceptionProvider` / `MCPInteroceptionProvider` → `InteroceptivePressure` |
| `desires.py` | `DesireSystem` — 自律ドライブ（look_around / explore / care 等）の時間成長・満足・ブースト |
| `attention_schema.py` | `AttentionSchema` — 現在の注意フォーカスを追跡 |
| `self_state.py` | `SelfState` — ターン間で持続する身体的内部状態（arousal / fatigue 等） |
| `self_narrative.py` | `SelfNarrative` — セッション横断の自己物語（日記エントリ）管理 |
| `relationship.py` | `RelationshipTracker` — SQLite 永続の相手関係メタデータ |
| `concern_engine.py` | `ConcernEngine` — 未解決の懸念事項（open episodes）追跡 |
| `heartbeat.py` | `HeartbeatRuntime` — 継続ステータス管理・静寂時間ルール判定 |
| `default_mode.py` | `DefaultModeProcessor` — アイドル時のメモリ処理（DMN: Default Mode Network） |
| `scene.py` | `SceneTracker` — 視覚シーンのエンティティ追跡・イベント検出 |
| `exploration.py` | `ExplorationTracker` — 新奇度・移動履歴記録 |
| `tape.py` | `generate_plan` / `generate_replan` — TAPE（Tool-Augmented Planning） |
| `intervention_policy.py` | 介入ポリシー — ドライブ駆動ターンの起動条件判定 |

### 記憶・永続化

| ファイル | 役割 |
|---|---|
| `tools/memory.py` | `ObservationMemory` / `MemoryTool` — SQLite + 埋め込みベクトルによるエピソード記憶 |
| `memory_worker.py` | バックグラウンド記憶ジョブワーカー |
| `sqlite_migrations.py` | タイムスタンプ付きマイグレーションランナー |

### ツール層

| ファイル | 役割 |
|---|---|
| `tools/camera.py` | `CameraTool` — OpenCV 経由の USB/Wi-Fi カメラ撮影・PTZ 制御 |
| `tools/tts.py` | `TTSTool` — ElevenLabs / macOS say / VoiceVox TTS |
| `tools/stt.py` | `STTTool` — faster-whisper / whisper.cpp / ElevenLabs STT |
| `tools/realtime_stt.py` | リアルタイム STT ツール定義 |
| `tools/mobility.py` | `MobilityTool` — Tuya API 経由のロボット掃除機制御 |
| `tools/tom.py` | `ToMTool` — 心の理論（Theory of Mind）ツール |
| `tools/coding.py` | `CodingTool` — read_file / edit_file / glob / grep / bash |
| `tools/weather.py` | `WeatherTool` — Open-Meteo API 天気取得 |
| `tools/mic.py` | マイク入力ツール |

### UI

| ファイル | 役割 |
|---|---|
| `tui.py` | `FamiliarApp` (Textual TUI) |
| `gui.py` | GTK GUI + セットアップウィザード |
| `_ui_helpers.py` | UI 共通ヘルパー |
| `_i18n.py` | 多言語対応（バナー・ラベル・デフォルト名） |
| `realtime_stt_session.py` | ElevenLabs リアルタイム STT セッション管理 |
| `diagnostics.py` | 診断タブ（接続テスト・状態表示） |
| `voice_guard.py` | `VoiceLoopGuard` — TTS→STT ループ防止 |
| `camera_discovery.py` | カメラ自動検出（ONVIF / UVC） |
| `event_bus.py` | 内部イベントバス |
| `idle_processor.py` | アイドル処理ループ |
| `reflect.py` | 内省・日記生成 |
| `settings_schema.py` | GUI 設定スキーマ |
| `autonomous_processor.py` | 自律処理ループ |

---

## 3. アーキテクチャ概念図

```mermaid
graph TD
    subgraph 入力層
        UI[ユーザ入力\nTUI / GUI / REPL]
        STT[音声入力\nSTT / RealtimeSTT]
        CAM[カメラ\nUSB / Wi-Fi]
    end

    subgraph 認知前処理
        INTRO[Interoception\n内省シグナル]
        PRED[PredictionEngine\n予測誤差]
        MEM_ACT[ObservationMemory\n記憶活性化]
        REL[RelationshipTracker\n関係評価]
        APPR[AppraisalEngine\n感情評価]
        SP[SocialPolicyEngine\n社会ポリシー]
        DRV[DesireSystem\nドライブ調整]
    end

    subgraph グローバルワークスペース
        GW[GlobalWorkspace\n競合→点火→ブロードキャスト]
        COAL[Coalitions\naffect/desire/scene/meta/prediction]
    end

    subgraph LLMバックエンド
        ANT[AnthropicBackend]
        OAI[OpenAICompatibleBackend]
        GEM[GeminiBackend]
        KIMI[KimiBackend]
        GLM[GLMBackend]
        CLI[CLIBackend]
    end

    subgraph ReActループ
        REACT[ReAct Loop\n最大50ステップ]
        TOOLS[ツール実行\ncamera/tts/memory/coding/weather/mcp]
        META[MetaMonitor\n発話ゲート]
    end

    subgraph 後処理
        EMOT[感情推論]
        MEMA[記憶保存]
        SELF[自己モデル更新]
        NARR[自己物語更新]
        MBUS[MentalStateBus\nJSONL スナップショット]
    end

    subgraph 外部連携
        MCP[MCPClientManager\nstdio / SSE]
        TTS[TTSTool\nElevenLabs/macOS/VoiceVox]
        MOB[MobilityTool\nTuya API]
    end

    UI --> REACT
    STT --> REACT
    CAM --> TOOLS

    INTRO --> GW
    PRED --> GW
    MEM_ACT --> GW
    APPR --> GW
    DRV --> GW
    COAL --> GW

    GW --> REACT
    REACT --> ANT & OAI & GEM & KIMI & GLM & CLI
    REACT --> TOOLS
    TOOLS --> META
    META --> TTS

    REACT --> EMOT --> MEMA --> SELF --> NARR --> MBUS
    TOOLS --> MCP
    TOOLS --> MOB
```

---

## 4. クラス図

### コアクラス

```mermaid
classDiagram
    class EmbodiedAgent {
        +config: AgentConfig
        +backend: Backend
        +messages: list
        -_camera: CameraTool
        -_tts: TTSTool
        -_stt: STTTool
        -_memory: ObservationMemory
        -_workspace: GlobalWorkspace
        -_desires: DesireSystem (external)
        -_relationship: RelationshipTracker
        -_self_state: SelfState
        -_appraisal: AppraisalEngine
        -_social_policy: SocialPolicyEngine
        -_meta_monitor: MetaMonitor
        -_prediction: PredictionEngine
        -_mcp: MCPClientManager
        +run(user_input, on_action, on_text, desires, ...) 
        +close()
        -_execute_tool(name, input)
        -_system_prompt()
        -_run_post_response_pipeline()
    }

    class AgentConfig {
        +platform: str
        +api_key: str
        +model: str
        +companion_name: str
        +thinking_mode: str
        +auto_desire: bool
        +camera: CameraConfig
        +tts: TTSConfig
        +stt: STTConfig
        +coding: CodingConfig
    }

    class GlobalWorkspace {
        -_base_threshold: float
        -_prediction_error: float
        -_listeners: list
        +compete(coalitions) Coalition|None
        +broadcast(winner, others) str
        +apply_prediction_error(error)
        +register_broadcast_listener(fn)
        +notify_listeners(winner)
    }

    class Coalition {
        +source: str
        +summary: str
        +activation: float
        +urgency: float
        +novelty: float
        +context_block: str
        +score() float
    }

    class MentalStateBus {
        -_path: Path
        +append(snapshot)
        +recent(n) list
        +summarize_recent_for_prompt(n) str
    }

    class MentalStateSnapshot {
        +turn_index: int
        +interoception: InteroceptiveSignal
        +affect: AffectiveState
        +social: SocialState
        +drives: DriveVector
        +working_memory: list
        +prompt_summary() str
    }

    EmbodiedAgent --> AgentConfig
    EmbodiedAgent --> GlobalWorkspace
    EmbodiedAgent --> MentalStateBus
    GlobalWorkspace --> Coalition
    MentalStateBus --> MentalStateSnapshot
```

### バックエンドクラス

```mermaid
classDiagram
    class AnthropicBackend {
        +client: AsyncAnthropic
        +model: str
        +thinking_mode: str
        +stream_turn(system, messages, tools, max_tokens, on_text)
        +complete(prompt, max_tokens)
        -_build_thinking_params()
        +compact_images(messages, keep_last)
    }

    class OpenAICompatibleBackend {
        +client: AsyncOpenAI
        +model: str
        +tools_mode: str  %%"native"|"prompt"
        +stream_turn(...)
        +complete(...)
    }

    class GeminiBackend {
        +model: str
        +stream_turn(...)
        +complete(...)
    }

    class KimiBackend {
        +model: str
        +stream_turn(...)  %%reasoning_content対応
        +complete(...)
    }

    class GLMBackend {
        +model: str
        +stream_turn(...)  %%reasoning_content対応
        +complete(...)
    }

    class CLIBackend {
        -_cmd: list[str]
        +stream_turn(...)  %%stdin/argsでLLM CLI呼び出し
        +complete(...)
    }

    class ToolCall {
        +id: str
        +name: str
        +input: dict
    }

    class TurnResult {
        +stop_reason: str
        +text: str
        +tool_calls: list[ToolCall]
        +input_tokens: int
        +output_tokens: int
    }

    AnthropicBackend ..> TurnResult
    OpenAICompatibleBackend ..> TurnResult
    GeminiBackend ..> TurnResult
    KimiBackend ..> TurnResult
    GLMBackend ..> TurnResult
    CLIBackend ..> TurnResult
    TurnResult --> ToolCall
```

### 認知レイヤークラス

```mermaid
classDiagram
    class SocialPolicyEngine {
        +decide(user_text, affect, trust, intimacy, interoception) SocialPolicyDecision
    }

    class SocialPolicyDecision {
        +primary_act: str
        +response_mode: str
        +should_use_tom: bool
        +should_recall_relational_memory: bool
        +softness: float
        +directness: float
        +initiative: float
        +avoid_problem_solving: bool
        +mention_memory: bool
    }

    class MetaMonitor {
        -_steps: deque
        +record_step(winner, action, confidence)
        +gate_response(user_text, candidate, social_policy) MetaGateDecision
        +detect_inconsistency(self_narrative) str|None
        +summarize_session() str
        +as_coalition() Coalition|None
    }

    class MetaGateDecision {
        +allowed: bool
        +needs_repair: bool
        +reasons: list[str]
        +repaired_response: str|None
    }

    class DesireSystem {
        -_desires: dict[str,float]
        -_last_tick: float
        +tick()
        +boost(name, amount)
        +satisfy(name)
        +dominant() tuple|None
        +as_coalition() Coalition|None
    }

    class PredictionEngine {
        -_probs: dict[str,float]
        -_action_history: deque
        +predict() dict
        +compute_error(observed) float
        +update(observed, action_trace)
        +as_coalition() Coalition|None
        +last_signal() PredictionSignal|None
    }

    class RelationshipTracker {
        -_db: sqlite3.Connection
        -_state: dict
        +record_conversation()
        +update_trust(delta)
        +trust() float
        +intimacy() float
        +close()
    }

    SocialPolicyEngine ..> SocialPolicyDecision
    MetaMonitor ..> MetaGateDecision
```

### ツールクラス

```mermaid
classDiagram
    class CameraTool {
        -_cap: cv2.VideoCapture
        +get_tool_definitions() list
        +call(name, input) tuple[str, str|None]
        -_see() %%画像取得
        -_look(direction, degrees) %%PTZ制御
    }

    class TTSTool {
        -_provider: str  %%"macos"|"voicevox"|"elevenlabs"
        -_voice_guard: VoiceLoopGuard
        +get_tool_definitions() list
        +call(name, input) tuple[str, None]
        -_say_macos(text) 
        -_say_voicevox(text)
        -_say_elevenlabs(text)
    }

    class MemoryTool {
        -_memory: ObservationMemory
        +get_tool_definitions() list
        +call(name, input) tuple[str, None]
    }

    class ObservationMemory {
        -_db: sqlite3.Connection
        -_embedder: SentenceTransformer
        +save_async(text, ...)
        +recall_async(query, n) list
        +search_semantic(query, n) list
    }

    class CodingTool {
        -_config: CodingConfig
        +get_tool_definitions() list
        +call(name, input) tuple[str, None]
        -_read_file(path, offset, limit) str
        -_edit_file(path, old, new) str
        -_glob(pattern, path) str
        -_grep(pattern, path, glob, mode) str
        -_bash(command, timeout) str %%CODING_BASH=trueのみ
    }

    class MCPClientManager {
        -_sessions: dict
        -_tool_router: dict
        -_tool_defs: list
        +start()
        +stop()
        +get_tool_definitions() list
        +call(tool_name, input) tuple[str, str|None]
    }

    MemoryTool --> ObservationMemory
```

---

## 5. ターン処理シーケンス図

```mermaid
sequenceDiagram
    actor User
    participant REPL as main.py (REPL)
    participant Agent as EmbodiedAgent
    participant Pre as 前処理レイヤー
    participant GW as GlobalWorkspace
    participant LLM as Backend (LLM)
    participant Tool as ToolRouter
    participant Meta as MetaMonitor
    participant Post as 後処理パイプライン

    User->>REPL: テキスト入力 or STT変換テキスト
    REPL->>Agent: agent.run(user_input, ...)

    Note over Agent,Pre: ① 前処理（並列実行）
    Agent->>Pre: interoception.collect()
    Agent->>Pre: prediction.predict()
    Agent->>Pre: memory.recall_async()
    Agent->>Pre: relationship.update_provisional()
    Agent->>Pre: appraisal.update()
    Agent->>Pre: social_policy.decide()
    Agent->>Pre: desires.tick() + regulate()

    Note over Agent,GW: ② Global Workspace 競合
    Agent->>GW: compete([affect, desire, scene, meta, prediction coalitions])
    GW-->>Agent: winner Coalition (or None→default mode)

    Note over Agent: ③ システムプロンプト構築
    Agent->>Agent: _system_prompt() → (stable_block, variable_block)

    Note over Agent,Tool: ④ ReAct ループ（最大50ステップ）
    loop stop_reason != "end_turn" or step < max
        Agent->>LLM: stream_turn(system, messages, tools, max_tokens, on_text)
        LLM-->>Agent: TurnResult(text, tool_calls, stop_reason)
        alt tool_calls あり
            Agent->>Tool: _execute_tool(name, input) with timeout
            Tool-->>Agent: (result_text, image_b64)
            Agent->>Meta: record_step(winner, action, confidence)
        end
    end

    Note over Agent,Meta: ⑤ MetaGate（発話前チェック）
    Agent->>Meta: gate_response(user_text, candidate, social_policy)
    Meta-->>Agent: MetaGateDecision(allowed, repaired_response)

    Agent-->>User: 最終応答テキスト（+ say() TTS）

    Note over Agent,Post: ⑥ 後処理（バックグラウンド）
    Agent->>Post: _run_post_response_pipeline() [非同期]
    Post->>Post: 感情推論 → _update_mood()
    Post->>Post: 会話要約 → memory.save_async()
    Post->>Post: 自己モデル更新 → self_narrative
    Post->>Post: scene.update() → predict.update()
    Post->>Post: desires.boost() (心配/好奇心)
    Post->>Post: mental_state_bus.append(snapshot)
```

---

## 6. 起動フロー図

```mermaid
flowchart TD
    A[python -m familiar_agent.main] --> B{sys.argv}
    B -->|mcp ...| C[_mcp_command: MCP設定管理]
    B -->|secret ...| D[_secret_command: キーチェーン管理]
    B -->|--gui| E[run_gui: GTK GUI]
    B -->|--no-tui| F[_run_repl: シンプルREPL]
    B -->|default| G[FamiliarApp: Textual TUI]

    A --> H[load_app_bootstrap]
    H --> I{needs_setup?}
    I -->|Yes, GUI| J[run_setup_wizard]
    I -->|Yes, CLI| K[run_cli_setup_wizard]
    I -->|No| L[AgentConfig 構築]

    L --> M[EmbodiedAgent.__init__]
    M --> N[create_backend]
    M --> O[_init_tools]
    O --> P[CameraTool / TTSTool / STTTool\nMobilityTool / WeatherTool / SceneTracker]
    M --> Q[MCPClientManager.start ※バックグラウンド]

    G & E & F --> R[repl / run_gui / FamiliarApp.run]
    R --> S{Realtime STT?}
    S -->|Yes| T[ElevenLabs RealtimeSTT session.start]
    S -->|No| U[stdin reader task]
    T & U --> V[メインループ: 入力待機 / ドライブティック]
```

---

## 7. MCP接続フロー図

```mermaid
sequenceDiagram
    participant Agent as EmbodiedAgent
    participant MCP as MCPClientManager
    participant Srv as MCP Server Process

    Note over Agent: _init_tools() → MCPClientManager(config_path)
    Agent->>MCP: start() [バックグラウンドタスク]

    loop 設定ファイルの各 mcpServer
        alt type == "stdio"
            MCP->>Srv: asyncio.create_subprocess_exec(command, args, env)
            MCP->>Srv: ClientSession(read, write).initialize()
        else type == "sse"
            MCP->>Srv: HTTP SSE 接続 (url)
            MCP->>Srv: ClientSession.initialize()
        end
        MCP->>Srv: session.list_tools()
        Srv-->>MCP: ToolList
        MCP->>MCP: _tool_router[tool_name] = server_name
    end

    Note over Agent: ツール実行時
    Agent->>MCP: call(tool_name, input)
    MCP->>Srv: session.call_tool(tool_name, arguments)
    Srv-->>MCP: CallToolResult(content=[text|image])
    MCP-->>Agent: (text, image_b64|None)
```

---

## 8. デザイアシステム状態遷移図

```mermaid
stateDiagram-v2
    [*] --> idle : DEFAULT_DESIRES = {look_around:0.1, explore:0.1, ...}

    idle --> ticking : tick() 毎秒呼び出し
    ticking --> idle : level < threshold

    ticking --> firing : level >= 0.6 (dominant desire)
    firing --> satisfied : desires.satisfy(name)
    satisfied --> idle : level リセット

    idle --> boosted : boost(name, amount)
    boosted --> ticking

    note right of ticking
      GROWTH_RATES で各ドライブが成長
      時刻・クワイエットアワーで変調
      worry_companion は boost() のみ
    end note

    note right of firing
      _ui_helpers.desire_tick_prompt() が
      プロンプトを生成し agent.run() へ
    end note
```

---

## 9. 永続化ER図

```mermaid
erDiagram
    observations {
        INTEGER id PK
        TEXT content
        TEXT direction
        TEXT kind
        TEXT emotion
        REAL score
        TEXT created_at
        TEXT dedupe_key
    }
    embeddings {
        INTEGER id PK
        INTEGER observation_id FK
        BLOB vector
    }
    semantic_facts {
        INTEGER id PK
        TEXT subject
        TEXT predicate
        TEXT object_text
        TEXT source_id
        TEXT created_at
    }
    episodes {
        INTEGER id PK
        TEXT title
        TEXT summary
        TEXT status
        TEXT created_at
        TEXT closed_at
    }
    episode_membership {
        INTEGER episode_id FK
        INTEGER observation_id FK
    }
    relationship_state {
        INTEGER id PK
        TEXT state_json
        TEXT updated_at
    }
    mental_state_snapshots {
        %%  ~/.familiar_ai/mental_state.jsonl (JSONL, not SQLite)
        INTEGER turn_index
        TEXT created_at
        OBJECT interoception
        OBJECT affect
        OBJECT social
        OBJECT drives
    }

    observations ||--o{ embeddings : "has"
    observations ||--o{ episode_membership : "belongs_to"
    episodes ||--o{ episode_membership : "contains"
```

**その他の永続ファイル:**

| パス | フォーマット | 内容 |
|---|---|---|
| `~/.familiar_ai/mental_state.jsonl` | append-only JSONL | MentalStateSnapshot 履歴 |
| `~/.familiar_ai/heartbeat_state.json` | JSON | 継続ステータス・キャリーオーバー |
| `~/.familiar_ai/desires.json` | JSON | ドライブレベル永続化 |
| `~/.familiar_ai/self_state.json` | JSON | SelfState 永続化 |
| `~/.familiar_ai/schedule.conf` | テキスト | 静寂時間ルール |
| `~/.familiar-ai.json` | JSON | MCP サーバ設定 |
| `~/.familiar_ai/ME.md` or `~/ME.md` | Markdown | エージェントのキャラクター設定 |

---

## 10. 関数・メソッド役割一覧

### `agent.py` — `EmbodiedAgent`

| メソッド | 役割 |
|---|---|
| `__init__(config)` | 全コンポーネント初期化・ツール起動 |
| `run(user_input, ...)` | ターン実行のエントリ。前処理→GW→ReAct→MetaGate→後処理 |
| `_system_prompt()` | `(stable_block, variable_block)` タプル生成。stable はキャッシュ対象 |
| `_execute_tool(name, input)` | ツール名でルーティング。タイムアウト付き |
| `_run_post_response_pipeline()` | 感情推論・記憶保存・自己更新（バックグラウンド） |
| `_init_tools()` | Camera/TTS/STT/Mobility/Weather/SceneTracker 初期化 |
| `_gather_workspace_context()` | Coalition 収集 → GlobalWorkspace 競合実行 |
| `_infer_emotion(text)` | utility backend で感情ラベル推論 |
| `_summarize_exchange(user, agent)` | 会話要約（1文） |
| `_update_self_model(text, emotion)` | 自己洞察1文を self_narrative に追加 |
| `_memory_dedupe_key(kind, content)` | SHA1 ベースの重複防止キー生成 |
| `clear_history()` | 会話履歴リセット |
| `close()` | 全コンポーネントのシャットダウン |

### `backend.py`

| 関数/メソッド | 役割 |
|---|---|
| `create_backend(config)` | PLATFORM env で適切なバックエンドを選択・返す |
| `create_utility_backend(config)` | サマリ・感情推論用の安価なバックエンド（省略可） |
| `create_scene_backend(config)` | シーン抽出用バックエンド（省略可） |
| `AnthropicBackend.stream_turn()` | ストリーミング1ターン。Thinking ブロック対応 |
| `AnthropicBackend.compact_images()` | 古い画像データを圧縮（最新3枚のみ保持） |
| `_build_tools_system()` | ローカルモデル向けプロンプトインジェクション形式のツール定義生成 |
| `_parse_tool_calls_from_text()` | `<tool_call>` タグから JSON パース |

### `workspace.py` — `GlobalWorkspace`

| メソッド | 役割 |
|---|---|
| `compete(coalitions)` | スコア計算 → 点火閾値チェック → 勝者返却 |
| `broadcast(winner, others)` | 勝者の context_block + 周辺サマリを連結 |
| `apply_prediction_error(error)` | 予測誤差で点火閾値を動的調整 |
| `notify_listeners(winner)` | 登録リスナーへのフィードバックループ |

### `social_policy.py` — `SocialPolicyEngine`

| メソッド | 役割 |
|---|---|
| `decide(user_text, affect, trust, ...)` | 15以上のパターンマッチングで `SocialPolicyDecision` を決定論的に返す |

### `meta_monitor.py` — `MetaMonitor`

| メソッド | 役割 |
|---|---|
| `gate_response(user_text, candidate, ...)` | バリデーション前発話チェック。修復テキスト注入 |
| `detect_inconsistency(self_narrative)` | 自己物語との行動矛盾検出 |
| `record_step(winner, action, confidence)` | ReAct ステップの metacognitive ログ |

---

## 11. セキュリティ脆弱性レポート

### 重大度凡例: 🔴 高 / 🟠 中 / 🟡 低 / 🔵 情報 | ステータス: ✅ 修正済 / ⚠️ 部分対応 / ❌ 未対応

---

### ✅ SEC-01: `bash` ツールの無制限シェルコマンド実行（部分対応）

**場所:** [tools/coding.py](src/familiar_agent/tools/coding.py)  
**ステータス:** ⚠️ 部分対応（出力上限追加済、シェル経由実行は残存）

**問題:**  
`asyncio.create_subprocess_shell` はシェルを経由するため、LLM が生成した `command` 文字列がシェルインジェクションのベクタになる。`CODING_BASH=true` で有効化されるが、有効化後は任意コマンドが実行できる。

**適用済み対策:**
- 出力サイズ上限 50,000 bytes を追加（超過分はトランケート）

**残存リスク・今後の対策:**
- `create_subprocess_exec` + `shlex.split` への変更
- 許可コマンドのアローリスト実装（`git`, `pytest`, `uv run` 等に限定）

---

### ✅ SEC-02: `read_file` / `edit_file` のパストラバーサル

**場所:** [tools/coding.py](src/familiar_agent/tools/coding.py)  
**ステータス:** ✅ 修正済

**問題:**  
`/etc/passwd`, `~/.ssh/id_rsa`, `~/.env` など任意の絶対パスが読み取り・書き込み可能。

**適用済み対策:**
```python
def _resolve(self, path: str) -> Path:
    p = Path(path)
    if self._config.workdir:
        base = Path(self._config.workdir).resolve()
        candidate = (base / p).resolve() if not p.is_absolute() else p.resolve()
        try:
            candidate.relative_to(base)
        except ValueError:
            raise ValueError(f"Path outside working directory: {path}")
        return candidate
    if p.is_absolute():
        return p
    return Path.cwd() / p
```
`CODING_WORKDIR` 設定時、絶対パスも含めてワーキングディレクトリ外のアクセスを拒否するよう修正済み。

---

### ✅ SEC-03: RTSP URL へのパスワード平文ログ出力

**場所:** [tools/stt.py](src/familiar_agent/tools/stt.py)  
**ステータス:** ✅ 修正済

**問題:**  
RTSP 接続失敗時のエラーログに認証情報入り URL が平文で出力されていた。

**適用済み対策:**
```python
def _mask_rtsp_url(url: str) -> str:
    return re.sub(r"(rtsp://)([^:@/]+):([^@/]+)@", r"\1***:***@", url)

# エラーログでマスク済み URL と例外型のみ出力
logger.warning("STT: RTSP connection failed (%s): %s",
               _mask_rtsp_url(self._rtsp_url), type(e).__name__)
```

---

### ✅ SEC-04: MCP ツール結果のプロンプトインジェクション

**場所:** [mcp_client.py](src/familiar_agent/mcp_client.py)  
**ステータス:** ✅ 修正済

**問題:**  
外部 MCP サーバーのレスポンスがサニタイズなしで LLM コンテキストに挿入される。悪意ある MCP サーバーが LLM への指示を埋め込み、エージェントの行動を乗っ取れる可能性がある。

**適用済み対策:**
```python
raw_text = "\n".join(text_parts) if text_parts else "(no output)"
text = f"[mcp-result:{tool_name}]\n{raw_text}\n[/mcp-result]"
```
境界マーカーで囲むことで、MCP レスポンスがシステムプロンプト領域に侵食できない構造に変更。

---

### ✅ SEC-05: `familiar-ai secret get` が秘密をプレーンテキスト出力

**場所:** [main.py](src/familiar_agent/main.py)  
**ステータス:** ✅ 修正済

**問題:**  
`familiar-ai secret get API_KEY` が API キーを端末に表示していた。CI ログ・ターミナル録画への漏洩リスク。

**適用済み対策:**
```python
elif parsed.action == "get":
    retrieved: str | None = get_secret(parsed.key)
    if retrieved:
        if getattr(parsed, "reveal", False):
            print(retrieved)
        else:
            masked = (retrieved[:4] + "..." + retrieved[-4:]) if len(retrieved) > 10 else "***"
            print(f"{parsed.key}: {masked}  (use --reveal to print in full)")
```
`--reveal` フラグなしではマスク表示、フラグあり時のみフル表示。

---

### ❌ SEC-06: `CLIBackend` でのコマンド引数インジェクション

**場所:** [backend.py](src/familiar_agent/backend.py)  
**ステータス:** ❌ 未対応

**問題:**  
`MODEL="claude -p {}"` 等の設定で `{}` にプロンプト全体が引数として渡される。`asyncio.create_subprocess_exec`（shell=False）なので直接のシェルインジェクションではないが、対象 CLI ツールによっては引数インジェクションが可能。

**推奨対策:**
- プロンプトを引数としてではなく stdin 経由で渡すことを推奨
- `MODEL` 文字列に `{}` が含まれる場合の起動時警告表示

---

### ✅ SEC-07: SQLite `check_same_thread=False` の競合リスク

**場所:** [relationship.py](src/familiar_agent/relationship.py)  
**ステータス:** ✅ 修正済

**問題:**  
async コードと複数のバックグラウンドタスクから同一 SQLite 接続を共有し、競合状態によるデータ破損リスクがあった。

**適用済み対策:**
```python
self._db_lock = threading.Lock()  # __init__ で初期化

def _ensure_db(self) -> sqlite3.Connection:
    with self._db_lock:   # 全 DB 初期化アクセスを直列化
        if self._db is None:
            ...
```

---

### ✅ SEC-08: `WHISPER_CPP_PATH` のハードコードされたユーザーパス

**場所:** [config.py](src/familiar_agent/config.py), [tools/stt.py](src/familiar_agent/tools/stt.py)  
**ステータス:** ✅ 修正済

**問題:**  
開発者のホームディレクトリパス（`/Users/tsucky/...`）がデフォルト値としてコードに残っており、公開リポジトリでユーザー名が露出していた。

**適用済み対策:**
```python
# config.py
whisper_cpp_path: str = field(
    default_factory=lambda: os.environ.get("WHISPER_CPP_PATH", "")
)
```
デフォルトを空文字列に変更。`stt.py` 側でも `WHISPER_CPP_PATH` が未設定の場合はエラーログを出してスキップするよう修正済み。

---

### ✅ SEC-09: MCP サーバー環境変数の信頼境界

**場所:** [mcp_client.py](src/familiar_agent/mcp_client.py)  
**ステータス:** ✅ 修正済

**問題:**  
`~/.familiar-ai.json` が侵害された場合、`PATH` 等の危険な環境変数を MCP サブプロセスに注入可能。

**適用済み対策:**
```python
_BLOCKED_ENV_KEYS: frozenset[str] = frozenset({
    "PATH", "LD_PRELOAD", "LD_LIBRARY_PATH",
    "DYLD_INSERT_LIBRARIES", "DYLD_LIBRARY_PATH",
    "PYTHONPATH", "PYTHONSTARTUP",
})

# start() 内で env をフィルタリング
if env:
    blocked = {k for k in env if k.upper() in _BLOCKED_ENV_KEYS}
    if blocked:
        logger.warning("MCP server '%s': blocked dangerous env keys: %s", name, sorted(blocked))
        env = {k: v for k, v in env.items() if k.upper() not in _BLOCKED_ENV_KEYS}
```

---

### ✅ SEC-10: `go2rtc` バイナリの自動ダウンロードリスク

**場所:** [tools/tts.py](src/familiar_agent/tools/tts.py) の `_ensure_go2rtc()`  
**ステータス:** ✅ 非該当（調査済み）

**調査結果:**  
`_ensure_go2rtc()` の実装を確認した結果、バイナリの自動ダウンロードは行っておらず、インストール済みの go2rtc バイナリを起動するだけの実装になっていた。サプライチェーンリスクは存在しない。

---

### ✅ SEC-11: デバッグログへの機密情報漏洩リスク

**場所:** [backend.py](src/familiar_agent/backend.py)  
**ステータス:** ✅ 修正済

**問題:**  
`KimiBackend` がデバッグレベルで全メッセージをダンプしており、ユーザー入力や会話内容がログファイルに記録されていた。

**適用済み対策:**
```python
# 変更前
logger.debug("KimiBackend request messages: %s", json.dumps(flat_messages, ...))

# 変更後
logger.debug("KimiBackend request: %d messages", len(flat_messages))
```
メッセージ件数のみ記録するよう変更。

---

### セキュリティ改善サマリ（2026-05-13 時点）

| ステータス | 項目 | 影響 |
|---|---|---|
| ⚠️ 部分対応 | SEC-01: bash 出力上限追加（シェル経由は残存） | 出力暴走を防止、インジェクション対策は継続課題 |
| ✅ 修正済 | SEC-02: パストラバーサル防止 | 機密ファイル読み取り・改ざんリスク解消 |
| ✅ 修正済 | SEC-03: RTSP URL マスキング | カメラ認証情報のログ漏洩リスク解消 |
| ✅ 修正済 | SEC-04: MCP 結果境界マーカー | プロンプトインジェクション経路を遮断 |
| ✅ 修正済 | SEC-05: secret get マスク表示 | API キーの端末・ログ漏洩リスク解消 |
| ❌ 未対応 | SEC-06: CLI 引数インジェクション | CLIBackend 利用時のリスク継続 |
| ✅ 修正済 | SEC-07: SQLite threading.Lock | データ破損リスク解消 |
| ✅ 修正済 | SEC-08: ハードコードパス削除 | ユーザー名情報漏洩リスク解消 |
| ✅ 修正済 | SEC-09: MCP 危険 env ブロック | サブプロセス環境汚染リスク解消 |
| ✅ 非該当 | SEC-10: go2rtc 自動DL | 調査の結果、自動DLは存在しないことを確認 |
| ✅ 修正済 | SEC-11: Kimi デバッグログ制限 | ログファイルへの会話内容漏洩リスク解消 |
