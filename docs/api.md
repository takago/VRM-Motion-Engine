# REST API・ストリーミング・MCP

[READMEに戻る](../README.md) · [キャプチャAPI・MCP](../CAPTURE.md#api) · [音声API](voice.md)

## RESTとストリーミング

OpenAI互換のモデル一覧とBearer認証を採用しています．`/v1/motions/*` は本プロジェクトの独自拡張です．Chat Completionsの代替やLLMへの自動ツール登録は行いません．

以下のcurl例はリポジトリ直下で同じシェルを使い，最初に `BASE` と `KEY` を設定してから実行します．

`GET /livez` はAPIプロセスの生存確認用です．WebConsoleの画面と同梱素材も認証なしで取得できます．ヘルスチェック，モデル一覧，生成・認識APIにはBearer認証が必要です．以下は初期設定の例です．

```bash
BASE=http://127.0.0.1:28003
KEY=$(sed -n 's/^MOTION_API_KEY=//p' .env)
curl -fsS -H "Authorization: Bearer $KEY" "$BASE/health"
curl -fsS -H "Authorization: Bearer $KEY" "$BASE/v1/models"
```

`/health` は各バックエンドのHTTP応答を照会し，一部が応答しなくても他のバックエンドを利用できます．全有効サービスが応答すればok，一部のみならdegraded，利用可能なサービスがなければunavailableです．`/v1/models` は応答したサービスのモデルを一覧表示します．生成側はAPIが起動していてもARDYの準備中の場合があるため，`make status` で生成コンテナのhealthy表示も確認してください．

### 生成した動きを再認識する流れ

生成と認識は別々に呼び出せます．両方を組み合わせる場合は，クライアントが生成結果を受け取り，認識したいVRMAを次のリクエストで送ります．

```mermaid
sequenceDiagram
    participant C as クライアント
    participant A as VRM-Motion-Engine
    participant G as text-to-vrma
    participant R as vrma-to-text
    C->>A: POST /v1/motions/generations
    A->>G: POST /v1/motions
    G-->>A: VRMAバイナリ
    A-->>C: wave.vrma
    C->>A: POST /v1/motions/descriptions
    A->>R: POST /v1/motions/describe
    R-->>A: 動作の英文と区間情報
    A-->>C: JSON（text，duration，segmentsなど）
```

### テキストからVRMAを生成

```bash
curl -fsS -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"ardy","input":"Wave the right hand","duration":4,"steps":4,"seed":42}' \
  "$BASE/v1/motions/generations" -o wave.vrma
```

`input` は必須です．`response_format` は既定の `vrma` または `json` です．`steps` は1〜10，`duration` は秒数です．`low_latency`，`continuous`，`segments`，`initialPose`，`targetPose`，`waypoints` は生成側の仕様に従って中継します．外部LLMによるプランニングとJEVは無効です．

```bash
curl -fsSN -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"input":"Wave the right hand","duration":4,"steps":4,"stream":true}' \
  "$BASE/v1/motions/generations"
```

生成元のNDJSONを1行ずつSSEに変換します．`meta`，`chunk`，`final` の順で，最後は `data: [DONE]` です．途中のchunkは関節トラックです．完成時の `vrma_base64` をデコードしてVRMAに戻せます．JSON指定時は `spec` が届きます．

### VRMAから動作説明を生成

```bash
curl -fsS -H "Authorization: Bearer $KEY" -F file=@wave.vrma \
  -F model=mg-motionllm-m2t "$BASE/v1/motions/descriptions"

curl -fsSN -H "Authorization: Bearer $KEY" -F file=@wave.vrma \
  -F stream=true -F window=4 -F hop=2 "$BASE/v1/motions/descriptions"
```

認識だけを試す場合は 上の `file=@wave.vrma` を `file=@motion_api/ui/wave.vrma` に変更すると，同梱サンプルを使えます．通常版は `mg-motionllm-m2t`，詳細版は `mg-motionllm-m2dt` です．ファイルの上限は16 MiB，通常60秒，SSEは600秒です．SSEはファイル受信後に解析し，captionイベントのstart，end，text，truncatedを順次返します．異常終了時はerrorイベントを返し，正常終了の[DONE]は送りません．

### WebSocketで連続認識

リポジトリ直下から，認識コンテナ内の同梱クライアントを使う例です．

```bash
docker compose --profile recognition exec -e VRMA_TO_TEXT_API_KEY="$KEY" vrma-to-text \
  python realtime_client.py --url 'ws://motion-api:28003/v1/motions/realtime?window=4&hop=2&policy=all'
```

クライアントはAuthorizationヘッダーで認証します．Origin付きのブラウザー接続は拒否します．ready受信後に1メッセージにつき独立したVRMAをバイナリで1本送ります（各10秒，16 MiB以内）．境界姿勢と腰の座標系をそろえてください．生成側の途中のchunkをそのまま送ることはできません．終了時は `{"type":"end"}` をテキストで送信し，doneを待ちます．`policy=latest` は最新優先，`all` は全区間です．`model` はファイル認識と同じ名前をクエリに指定できます．

### 現在姿勢からの連続認識と自律行動

`WS /v1/motions/poses/realtime` はVRMAファイルを中間生成せず，22関節の姿勢履歴から認識します．`session_id` は姿勢条件付き生成・音声・キャプチャに利用でき，明示的な `initialPose` が優先されます．詳細は [Pose Stream v1](pose-stream-v1.md) と [Behavior v2](behavior-v2.md) を参照してください．

### ストリームの選び方

```mermaid
flowchart TD
    task{"何を処理する？"}
    task -->|テキストから動作を生成| gen["POST /v1/motions/generations<br/>stream=true"]
    task -->|動作を認識| input{"入力は完成済み？"}
    gen -->|SSE| result["meta → chunk → final<br/>完成版はfinalから取得"]
    input -->|完成したファイル| file["POST /v1/motions/descriptions<br/>stream=true"]
    input -->|現在姿勢| pose["WebSocket /v1/motions/poses/realtime"]
    pose --> obs["認識結果と任意の行動制御"]
    input -->|順次届くVRMA| live["WebSocket<br/>/v1/motions/realtime"]
    file -->|SSE| captions["区間ごとの英文 → [DONE]"]
    live -->|双方向通信| updates["VRMAを送信しながら英文を受信<br/>endを送信 → doneを受信"]
```

生成側の `chunk` は関節トラックのJSONです．認識側のWebSocketには，単独で再生できるVRMAを送ります．生成結果をファイルとして再認識する場合は，`final.vrma_base64` をデコードして使います．

## MCPサーバー

MCPクライアントから生成・認識・音声指示による生成・ネットワーク映像キャプチャを呼び出せます．接続方式は **Streamable HTTP**，URLは `http://127.0.0.1:28003/mcp`，HTTPヘッダーは `Authorization: Bearer <MOTION_API_KEYの値>` です．同じホスト上のクライアントを想定しています．別コンテナから接続する場合は到達可能なホスト名を指定してください．APIキーはクライアントの認証設定にのみ登録してください．Originヘッダー付きのブラウザからの直接接続は拒否します．

既存環境は `make up-api` でAPIを再ビルドし，`make test-mcp` で初期化，ツール一覧，バックエンドの状態を確認できます．このテストは推論を実行しません．生成・認識にはそれぞれのバックエンドを起動してください．

| ツール | 引数 | 戻り値 |
|---|---|---|
| `motion_status` | なし | バックエンドの状態とモデル一覧 |
| `generate_motion` | 英語の `prompt`，任意で `duration`（秒，既定4，最大60），`steps`（1〜10，既定4），`seed` | `motion_id`，`download_url`，`expires_in`，`download_path`，`bytes` |
| `describe_motion` | `motion_id`，任意で `detailed`（既定false，trueはM2DTが必要） | 動作の説明とモデル情報 |

例えばツール呼び出しに対応したLLMに「右手を振る動作を4秒生成し，生成した動きを認識して日本語で説明して」と依頼します．クライアントが `generate_motion` の結果の `motion_id` を `describe_motion` に渡します．MCPは完了結果を返します．途中経過の取得には既存のSSEを利用してください．アバターの自動再生は行いません．

### ブラウザでVRMAをダウンロードする

`generate_motion`，`generate_motion_from_voice` と `POST /v1/motions/files` は，署名付きの `download_url` を返します．「生成したVRMAのダウンロードリンクも表示して」と依頼するときは，クエリを含むURL全体をそのまま使います．リンクを持つ人は有効期間中，その1ファイルをAPIキーなしで繰り返し取得できます．URLの共有範囲に注意し，リバースプロキシのアクセスログにクエリを残さないようにしてください．

Composeの既定は `http://127.0.0.1:28003`（ポートは `MOTION_PORT` に連動）です．別のPCやスマートフォンから開く場合は，**ブラウザからアクセスできる**公開ベースURLを `.env` に設定し，`make up-api` で反映してください．設定だけでは外部に公開されません．例として次の設定では，HTTPSプロキシで `/motion/v1/motions/files/` へのGETをAPIの `/v1/motions/files/` にクエリ付きで転送します．プロキシ側でもBearer認証を必須にするとリンク単独では取得できません．署名はAPI側が検証します．

```dotenv
MOTION_PUBLIC_BASE_URL=https://example.org/motion
```

署名の有効期間は600秒（`expires_in`）です．保存件数超過や再起動で先に無効になることがあります．`download_path` は従来どおりBearer認証で取得できます．

### 手持ちのVRMAを登録する

手持ちのVRMAを認識する場合は，先に次のコマンドで登録し，返された `motion_id` を使います．生成・登録したファイルは `GET` で `download_path` を同じAPIのベースURLに続け，Bearer認証で取得できます．

```bash
KEY=$(sed -n 's/^MOTION_API_KEY=//p' .env)
curl -fsS -H "Authorization: Bearer $KEY" -F file=@motion_api/ui/wave.vrma \
  http://127.0.0.1:28003/v1/motions/files
```

一時IDは発行から10分間有効です．1件最大16 MiB，APIプロセス全体で直近8件まで保持し，超過時は古い順に破棄します．期限切れのデータは次の保存・取得時に解放します．同じキーを利用するクライアント間で共有され，プロセス再起動で失われます．標準の単一ワーカーで運用してください．通常のREST生成・認識はこの一時保存を利用しません．
