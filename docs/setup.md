# 導入・運用ガイド

[READMEに戻る](../README.md) · [キャプチャ詳細](../CAPTURE.md) · [音声設定](voice.md) · [統合設定](configuration.md) · [旧環境の移行](migration.md)

## Dockerの事前確認

Linux x86_64でGit，Make，OpenSSL，Python 3，Docker Engine，Docker Compose v2.30以降を用意します．
生成・キャプチャにはNVIDIA GPUと対応ドライバ，NVIDIA Container Toolkitが必要です．認識のみならCPUでも動作します．モデルやコンテナの初回取得にはネット接続と空きディスク容量が必要です．

```bash
docker version
docker compose version
# GPUを使用する場合
nvidia-smi
docker run --rm --gpus all ubuntu:24.04 nvidia-smi
```

Dockerのソケット権限がない場合は，管理者が適切な権限を設定してください．通常のDockerで `docker` グループを使用する場合は `sudo usermod -aG docker "$USER"` を実行して再ログインします（同グループはroot相当の権限を持ちます）．NVIDIAランタイムエラーの場合は [NVIDIA Container Toolkit公式導入手順](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) を参照します．Dockerの再起動は他の稼働中サービスに影響する場合があります．

## 新規導入

```bash
git clone --recurse-submodules https://github.com/takago/VRM-Motion-Engine.git
cd VRM-Motion-Engine
make init
make config
make up
```

`make init` は `.env` にモーション用キーと管理者キーを生成し，標準モデルディレクトリを準備します．既存の `.env` は上書きしません．映像も利用する場合は `make up-all`，認識もGPUで実行する場合は `GPU=1` を追加します．`make config` は解決されたCompose設定と音声・映像設定を検証するもので，外部APIへの接続や管理画面の保存済み設定全体を検証するものではありません．

WebConsoleは `http://127.0.0.1:28003/` です．遠隔サーバでは手元の端末で `ssh -N -L 28003:127.0.0.1:28003 user@server` を実行して同じURLを開けます．マイクとブラウザカメラにはHTTPSまたはlocalhostが必要です．

## 既存環境の更新

既存のGitクローン内で実行します．未コミットの変更やサブモジュール内の変更がないことを確認してください．

```bash
git status
git submodule status
docker compose ls
# 必要なら .env の COMPOSE_PROJECT_NAME を既存のプロジェクト名に固定
(umask 077; cp .env "$HOME/VRM-Motion-Engine.env.backup-$(date +%Y%m%d-%H%M%S)")
make update
make init
```

`make update` は現在のブランチをfast-forwardで更新し，固定されたサブモジュールを取得します．タグにdetached checkoutしている場合は，更新するブランチに切り替えてください．`make init` は既存の `.env` を上書きしません．
新規環境の `.env` は `VIDEO_ENABLED=0` と内部URLを含みます．`make up-all` は映像を有効にして起動するためURLの編集は不要です．通常の `make up` で映像を使う場合は `VIDEO_ENABLED=1` を追加・変更します．旧設定でフラグがない場合はURLによる有効・無効を維持します．既存の単体版が同じUDPポートを使っている場合は停止するかポートを変更してください．

```bash
make config
make up  # 従来の起動コマンドに置き換える
make status
```

認識をGPUで使用していた場合は従来の起動コマンドに `GPU=1` を追加します．キャプチャが不要なら `make up`（または `make up GPU=1`）で起動し，`VIDEO_ENABLED=0` にします．サービスを減らす場合は先に `make down` を実行します．同じComposeプロジェクト・モデル保存先を使用し，`.env` の秘密情報をコミットしないでください．

## キャプチャ設定

外部のキャプチャサーバーを使う場合は `VIDEO_ENABLED=1` と `VIDEO_TO_VRMA_URL` を設定し，`make up` で起動します．`make up-all` と `make up-capture` はローカル専用なので，外部URLが設定されている場合はエラーを表示します．

`.env` の `CAPTURE_GPU` はホストのGPU番号またはUUIDです．`CAPTURE_BIND_IP` と `CAPTURE_SRT_PORT` はホスト側のSRT受信IPとUDPポートを指定します．標準は `127.0.0.1:9001` です．LANから受信する場合はホストのLAN IPを設定してアクセスを制限します．その他は [CAPTURE.md](../CAPTURE.md) と [.env.example](../.env.example) を参照してください．

## 困ったとき

| 症状 | 確認と対処 |
|---|---|
| ブラウザで開けない | サーバーで `curl -fsS http://127.0.0.1:28003/livez` を実行します．`{"status":"ok"}` が返る場合は，ブラウザ側のSSH転送とポート番号を確認します． |
| サンプルは動くが生成できない | `make status` で `text-to-vrma` を確認します．`starting` なら `make logs` でモデル取得の進捗を確認します．`make up-api` だけで起動した場合は `make up` で両バックエンドも起動します． |
| `401` またはAPIキーのエラー | サーバーの `.env` から `MOTION_API_KEY` の値だけをコピーし，「API接続」で再入力します． |
| M2DTを選ぶと `409 Backend rejected request or unavailable` | 標準設定では **M2T · 通常** を選び直して「解析する」を押します．詳細認識が必要なら[認識モデルを切り替えます](#認識モデルの切り替え)． |
| `unhealthy` や `Restarting` が続く | 下のコマンドで該当サービスのログを確認します．GPUメモリ不足の場合は `nvidia-smi` で他のプロセスの使用量も確認します． |

```bash
docker compose --profile generation logs --tail=80 text-to-vrma
docker compose --profile recognition logs --tail=80 vrma-to-text
```

### GPUの指定

生成・認識・キャプチャでそれぞれ1台のGPUを選べます．生成コンテナには指定したGPUだけを公開します．さらに，text-to-vrma側でもLLM2Vecが推論時にロード先のデバイスを使い続けるようにしています．

既存環境の更新は [更新手順](#既存環境の更新) を参照してください．保存済みのモデルは同じComposeプロジェクトと保存先を維持すれば再利用できます．

```bash
nvidia-smi --query-gpu=index,name,memory.total,uuid --format=csv
```

例えば生成にGPU 0，認識にGPU 1を使う場合は，プロジェクト直下の `.env` に以下を設定します．既存の `.env` は `make init` で上書きされないため，項目がなければ追記してください．

```dotenv
GENERATION_GPU=0
RECOGNITION_GPU=1
CAPTURE_GPU=0
```

各値はホスト側の番号または `GPU-` で始まるUUIDを1つ指定します．未指定・空欄の場合はいずれもGPU 0です．

| 起動コマンド | 生成 | 認識 |
|---|---|---|
| `make up` | `GENERATION_GPU` | CPU |
| `make up GPU=1` | `GENERATION_GPU` | `RECOGNITION_GPU` |

`GPU=1` は認識のGPU利用を有効にするスイッチです．変更後は希望の起動コマンドを再実行します．再起動だけでは変更は反映されません．コンテナ内のGPU番号は振り直される場合があるので，ホストのUUIDと照合してください．

```bash
docker compose --profile generation exec text-to-vrma nvidia-smi -L
# 認識もGPUで起動した場合のみ
docker compose -f compose.yaml -f compose.gpu.yaml --profile recognition exec vrma-to-text nvidia-smi -L
```

### 認識モデルの切り替え

WebConsoleの選択欄は，解析に使うモデルを指定します．認識サーバーが起動時に読み込むモデルは，`.env` の `VRMA_MODE` で決まります．

| `VRMA_MODE` | 解析に使えるモデル | APIの `model` |
|---|---|---|
| `m2t`（既定） | M2T · 通常 | `mg-motionllm-m2t` |
| `m2dt` | M2DT · 詳細 | `mg-motionllm-m2dt` |
| `both` | 通常と詳細の両方 | 上記のいずれか |

詳細認識だけを使う例です．`.env` の `VRMA_MODE=m2t` を `VRMA_MODE=m2dt` に変更し，現在の構成に合うコマンドを1つ実行します．

| 現在の認識環境 | 変更を反映するコマンド |
|---|---|
| CPU | `make up-recognition` |
| GPU | `make up-recognition GPU=1` |

初めて使うモデルは起動時にダウンロードされます．`make status` で `vrma-to-text` が `healthy` になったら，「M2DT · 詳細」を選んで解析します．`both` は両モデルを同時に読み込むため，より多くのメモリを使います．

## 起動と停止

| コマンド | 操作 |
|---|---|
| `make up` | API，生成（GPU），認識（CPU） |
| `make up GPU=1` | API，生成（GPU），認識（GPU，cu128） |
| `make up-api` | APIのみ．別途設定した既存サーバーに接続 |
| `make up-generation` | 生成のみ更新（APIが未起動ならAPIも起動） |
| `make up-recognition` | 認識のみ更新（APIが未起動ならAPIも起動）．GPUを使う場合は `GPU=1` を追加 |
| `make up-capture` | APIとキャプチャ（GPU） |
| `make up-all` | API，生成（GPU），認識（CPU），キャプチャ（GPU） |
| `make up-all GPU=1` | API，生成・認識・キャプチャ（GPU） |
| `make down` | 全サービスを停止・削除．モデルは保持 |
| `make update` | Gitをfast-forwardで更新し，固定先のサブモジュールを取得 |
| `make help` | 利用可能な操作の一覧 |
| `make config` | Compose・音声・映像設定の検証 |
| `make status` / `make logs` | 稼働状況・ログ（Ctrl+Cで表示だけ終了） |
| `make apply-settings` | 管理設定をホスト側のCompose設定へ出力 |
| `make test` / `make test-mcp` | 稼働中サービスに対するスモークテスト |

起動するサービスを減らす場合は，先に `make down` を実行します．`make update` 後は希望の構成で起動し直します． 部分更新では全プロファイルを認識させ，対象サービスのみを `--no-deps` 付きで更新します．他の稼働中のコンテナを削除しないよう `COMPOSE_REMOVE_ORPHANS=false` を指定します．`make up-api` は停止済みのバックエンドを起動しないので，必要なサービスが停止している場合は `make up` または `make up-all` を実行してください．ローカルキャプチャが稼働しAPIで有効な場合はAPI単体更新でもその状態を引き継ぎます．`VIDEO_ENABLED=0 make up-api` で明示的に無効化できます（管理設定の上書きがある場合はそちらが優先）．

`make` はシンボリックリンク経由でも実体ディレクトリをComposeのプロジェクトディレクトリとして指定します．独自のプロジェクト名を使用中の場合は `.env` に既存の `COMPOSE_PROJECT_NAME` を設定してください．名前を変更すると既存コンテナ・ネットワーク・ボリュームが別プロジェクトとして扱われるため，安易に変更しないでください．

生成・キャプチャのモデルはComposeの名前付きボリュームに，認識側は既定で `./models` に残ります．`docker compose down -v` はモデル用ボリュームを削除するため通常の更新では使用しません．過去のプロジェクトの生成用ボリュームは自動では引き継がれません．同じGPUで既存サーバーを動かしている場合はメモリ使用量に注意してください．

## 設定

管理画面，LLM・ASR，言語，保存設定の優先順位は [統合設定](configuration.md) を参照してください．

- 既定の公開先は `127.0.0.1:28003` です．`MOTION_HOST` と `MOTION_PORT` で変更できます．別マシンから使う場合はTLS終端とアクセス制限を用意してください．
- `MOTION_API_KEY` がクライアント用のキーです．OpenAI-Compat-Gateway経由ではバックエンドキーによるパススルーを想定しています．SSEはプロキシの応答バッファリングを無効にし，WebSocketはUpgrade中継が必要です．
- 生成・認識・キャプチャのHTTP APIはホストに公開せず，各専用DockerネットワークでAPIと通信します．生成・認識の内部接続は既定でキーなしです．キャプチャには既定で `MOTION_API_KEY` を使用し，SRT用UDPポートのみ別途公開します．信頼できるコンテナだけを接続してください．
- 外部の推論サーバーを使う場合は `.env` の `TEXT_TO_VRMA_URL` と `VRMA_TO_TEXT_URL` にコンテナから到達できるベースURL（末尾の /v1 なし）を設定します．必要に応じて `TEXT_TO_MOTION_API_TOKEN` と `VRMA_TO_TEXT_API_KEY` に各サーバーのキーを設定します．クライアント用のキーはバックエンドに転送しません．コンテナ内のlocalhostはAPIコンテナ自身です．
- 片方を使わない場合はそのURLを明示的に空にしてください．例えば認識だけを使う場合は `TEXT_TO_VRMA_URL=` として `make up-recognition` を実行します．
- 既存の認識用モデルを再利用する場合は `VRMA_MODEL_DIR` に書き込み可能な既存ディレクトリの絶対パスを設定します．`VRMA_MODE` は `m2t`，`m2dt`，`both` から選択できます．`VRMA_OFFLINE=1` は認識側のモデル取得を禁止します．シェルでexport済みの変数は .env より優先されます．
