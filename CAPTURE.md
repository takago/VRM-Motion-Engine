# Video-to-VRMA — キャプチャ詳細

[READMEに戻る](README.md) · [導入と設定](docs/setup.md)

VRM-Motion-Engine の Capture バックエンドは `backends/video-to-vrma` を使用します．Gitサブモジュールとして固定され，別コンテナで稼働します．通常の更新は [更新手順](docs/setup.md#既存環境の更新) に従ってください．

## 設定

`make up-all` または `make up-capture` でローカルキャプチャを起動する場合，URLの編集は不要です．通常の `make up` でも利用する場合は `VIDEO_ENABLED=1` とします．既存の `.env` は維持されます．
GPUやSRT受信先を変更する場合は `.env` を編集してください．重複行は作らないでください．

```dotenv
VIDEO_ENABLED=1
VIDEO_TO_VRMA_URL=http://video-to-vrma:28004
CAPTURE_GPU=0
CAPTURE_BIND_IP=127.0.0.1
CAPTURE_SRT_PORT=9001
```

`CAPTURE_API_KEY` を未設定または空にすると既存の `MOTION_API_KEY` が使われます．
異なるバックエンドキーを指定することもできます．ブラウザに渡すのは常に `MOTION_API_KEY` です．
Captureを無効にする場合は `VIDEO_ENABLED=0` とし，`make down` の後で `make up` を実行します．`make up-all` と `make up-capture` はこのフラグを上書きして有効にします．旧設定でフラグ未記載の場合は従来のURL指定による有効・無効を維持します．

同じホストで単体版 video-to-vrma が起動中の場合，そのままでは UDP 9001 が競合します．
単体版のディレクトリで `make down` を実行するか，`CAPTURE_SRT_PORT` を変更してください．
後者では内部の受信ポート 9001 はそのままです．LAN から SRT を受信する場合は
`CAPTURE_BIND_IP` をサーバの LAN IP に設定し，UDP のアクセスを制限してください．

`CAPTURE_SOURCES` は管理者が登録する JSON マッピングです．既定では `camera` が
SRT 受信ソース（WebConsole 表示名は `SRT-stream`）です．RTSP 等も登録できます．
RTP/UDP を追加する場合，コンテナに必要な UDP ポートを個別に公開してください．
ユーザが API リクエストで任意の URL を指定することはできません．

## 起動

```sh
make config
make up-capture      # API と capture のみ追加・更新
make status
make logs
# generation/recognition/capture を全部起動する場合
make up-all
# 認識も GPU を使用する場合
make up-all GPU=1
```

`make up` は generation と recognition を起動し，明示的な `VIDEO_ENABLED=1` と内部URLが指定されていれば capture も起動します．
`make down` は Capture を含む統合コンテナを停止します．
Capture のモデルは `capture-data` ボリュームに保持されます．単体版の `model-cache`
とは別ボリュームなので，初回は重みの再取得が発生する可能性があります．

統合版の WebConsole は `http://127.0.0.1:28003/` です．
video-to-vrma の 28004/TCP は Compose ネットワーク内だけで公開し，
単体版 WebUI は統合利用時にはアクセスさせません．

<a id="webui"></a>

## WebConsole

1. API接続で `MOTION_API_KEY` を入力します．
2. `Capture` タブを開きます．Camera / SRT-stream / 登録済みストリームが表示されます．
3. Camera はブラウザのカメラを選択します（HTTPS または localhost が必要）．
4. FPS / チャンク秒 / 最大秒 / 録画 / 空間移動を設定し，開始・再接続を押します．
5. SRT-stream の場合は送信を開始します．Camera の場合はブラウザの許可を承認します．
6. 終了後「録画VRMAを読み込む」で既存プレイヤーに取り込み，保存または認識できます．

ライブ表示には最新のボーン回転・腰位置を取得する pose API を利用します．
VRMAチャンクは従来通りバックエンドが生成し，外部クライアントは SSE で取得できます．
ブラウザのカメラ映像は JPEG バイナリで送信し，ACK を受け取ってから次のフレームを送ります．
既存のキャプチャを再開する場合は「開始・再接続」を使用してください．
既存セッションが別ブラウザで Camera を使用中の場合，停止してから開始し直します．
キャプチャ中にページを閉じるとローカルカメラは停止しますが，サーバ側ジョブは残ることがあります．
再接続または停止が可能です．新規開始時には直前の録画が置き換わるので必要なファイルは保存してください．

## API

共通 Bearer 認証付きの `http://127.0.0.1:28003/v1/motions/captures` を使用します．
バックエンドの認証情報はゲートウェイが付与します．

| Method | Suffix | Function |
|---|---|---|
| GET | `/health` | readiness, sources |
| GET | `/current` | latest session or null |
| POST | (none) | start |
| GET | `/{id}` | status |
| POST | `/{id}/stop` | stop |
| GET | `/{id}/pose` | latest pose |
| GET | `/{id}/preview` | JPEG |
| GET | `/{id}/stream` | SSE (VRMA chunks) |
| GET | `/{id}/file` | recorded VRMA |
| WS | `/{id}/camera` | JPEG input |

Camera WebSocket のネイティブクライアントは Upgrade 時に `Authorization: Bearer <MOTION_API_KEY>` を送信します．接続後の認証 JSON は不要です．
`ready` を受信してから JPEG を送り，以後 `ack` を待ちます（最大 2 MiB）．URL にキーは含めません．
任意の Authorization ヘッダを設定できない同一オリジンの内蔵 WebConsole では，直接接続時に限り従来の初回 JSON `{"api_key":"MOTION_API_KEYの値"}` を利用できます．外部の汎用ゲートウェイ経由では Bearer ヘッダ方式を使ってください．不正な Authorization ヘッダは JSON 認証にフォールバックしません．
Engine と内部 video-to-vrma バックエンド間の既存認証プロトコルは変更していません．
ブラウザの Origin は同一ホストに制限しています．リバースプロキシは公開 Host を維持し，
WebSocket Upgrade と SSE の非バッファリングを許可してください．認識用WebSocketは [APIガイド](docs/api.md) を参照してください．

### MCP

`capture_sources`, `start_capture`, `capture_status`, `stop_capture`, `download_capture` を利用できます．
MCP から開始できるのは登録済みネットワーク映像ソースのみです．
録画完了後の `download_capture` は既存の一時署名付きURL（16 MiB上限）を返します．
より大きな録画は REST の `/file` を使用してください．

## 動作確認

`make status` と `make logs` でサービスを確認し，WebConsoleまたはRESTで開始・停止・録画・再生・認識を試します．SRTはEngineを経由せずキャプチャサービスに直接送信します．GPU・実映像・ブラウザ・MCPを含む検証手順は [開発ガイド](docs/development.md) を参照してください．
