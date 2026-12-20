# VRM-Motion-Engine

[English](README.en.md) · [MotionAI](https://github.com/takago/MotionAI) · [Releases](https://github.com/takago/VRM-Motion-Engine/releases)

**3Dキャラクターの動作を生成・認識・制御するオープンソースのモーションエンジン．**

VRMキャラクターの現在姿勢を共有し，文章や音声から動作を生成したり，映像から動作を取得したりできます．生成と再生を並行して行うことで，キャラクターを継続的に動かせます．[FusionVRM](https://github.com/takago/FusionVRM) などのAIキャラクターやゲーム，XRアプリケーションの共通サーバとして利用できます．

## 特徴

- 文章・音声指示からVRMAを生成．
- VRMAやリアルタイムの骨格データから動作を認識．
- 現在姿勢を考慮したモーション生成と連続再生．
- LLMによる自律行動の計画，先行生成，立位復帰（開発中）．
- カメラやネットワーク映像からのリアルタイムモーションキャプチャ．
- REST API，SSE，WebSocket，MCP，統合設定，多言語処理に対応．

## システム構成

```mermaid
flowchart TD
    C["FusionVRM / MotionAI-DotNet / WebConsole"] <-->|"REST / SSE / WebSocket / MCP"| E["VRM-Motion-Engine"]
    E <--> T["text-to-vrma"]
    E <--> R["vrma-to-text"]
    E <--> V["video-to-vrma"]
    E --- A["voice-to-vrma (library)"]
    E <--> L["LLM / ASR APIs"]
    A <--> L
    S["SRT video"] --> V
```

| バックエンド | 役割 |
|---|---|
| [text-to-vrma](https://github.com/takago/text-to-vrma) | 文章からモーションを生成 |
| [vrma-to-text](https://github.com/takago/vrma-to-text) | VRMA・姿勢から動作を認識 |
| [voice-to-vrma](https://github.com/takago/voice-to-vrma) | 音声認識とモーション指示の解釈（Engine内のライブラリ） |
| [video-to-vrma](https://github.com/takago/video-to-vrma) | 映像からモーションキャプチャ |

## クイックスタート

Linux x86_64，Git，Make，OpenSSL，Python 3，Docker Engine，Docker Compose v2.30以降が必要です．生成・映像キャプチャにはNVIDIA GPUと対応ドライバ，[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) が必要です．認識はCPUでも動作します．

```bash
git clone --recurse-submodules https://github.com/takago/VRM-Motion-Engine.git
cd VRM-Motion-Engine
make init
make config
make up
```

既定では生成はGPU 0，認識はCPUで起動します．初回はモデル取得とイメージのビルドが必要です．`make init` は既存の `.env` を上書きしません．

| 利用目的 | コマンド |
|---|---|
| サンプル再生・APIのみ（GPU不要） | `make up-api` |
| 生成・認識 | `make up` |
| 生成・認識・映像キャプチャ | `make up-all` |
| 上記すべて，認識もGPU | `make up-all GPU=1` |

GPUの割当や個別サービスの起動は[導入・運用ガイド](docs/setup.md)を参照してください．

## WebConsoleで試す

[http://127.0.0.1:28003/](http://127.0.0.1:28003/) を開きます．付属のMiloとサンプルVRMAは認証なしで再生できます．AI機能には「API接続」で `.env` のモーション用キーを入力します．キーを公開しないでください．

```bash
sed -n 's/^MOTION_API_KEY=//p' .env
```

- 「モーション生成」で `Wave your right hand.` を入力して生成・再生．
- 「おまかせ連続」で次の動作を先行生成．
- 「連続動作認識」で現在の動作を認識．
- LLMを設定すると，行動指針や立位復帰による自律動作を利用可能．

![WebConsoleの画面例（旧名称時のスクリーンショット）](docs/motion-studio.png)

音声にはASRとLLMの設定，映像にはキャプチャサービスが必要です．マイク・カメラにはHTTPSまたはlocalhostを使用してください．詳細は[WebConsole](docs/studio.md)，[音声](docs/voice.md)，[映像](CAPTURE.md)を参照してください．

## 更新と運用

```bash
make status
make update
make up
```

`make update` は現在のブランチと固定サブモジュールを更新します．再起動には従来の起動コマンド（`make up-all GPU=1` など）を使ってください．既存プロジェクト名・設定・モデルを保持するため，[更新手順](docs/setup.md#既存環境の更新)を確認してください．`make help` で操作一覧を表示できます．

## クライアントとAPI

[MotionAI](https://github.com/takago/MotionAI) の共通サーバとして，[FusionVRM](https://github.com/takago/FusionVRM) や [MotionAI-DotNet](https://github.com/takago/MotionAI-DotNet) から利用できます．自律行動にはbehavior-v2対応クライアントが必要です（FusionVRM v0.48.0，MotionAI-DotNet v0.5.0を確認の基準とする）．姿勢通信はPose Stream v1です．

REST APIとMCPは同じモーション用Bearerキーを利用します．`/v1/motions/*` は本プロジェクト独自のAPIです．[APIガイド](docs/api.md)に呼び出し例があります．

## ドキュメント

| 文書 | 内容 |
|---|---|
| [導入・運用](docs/setup.md) | 起動，更新，GPU，外部サービス，障害対処 |
| [統合設定](docs/configuration.md) | 管理画面，LLM・ASR，多言語，設定の反映 |
| [WebConsole](docs/studio.md) | ブラウザ操作，連続生成，自律行動 |
| [音声指示](docs/voice.md) / [映像キャプチャ](CAPTURE.md) | 入力・接続・API |
| [REST・SSE・WebSocket・MCP](docs/api.md) | APIとサンプル |
| [Pose Stream v1](docs/pose-stream-v1.md) / [Behavior v2](docs/behavior-v2.md) | 姿勢・行動制御の通信仕様 |
| [開発](docs/development.md) | 構成，ビルド，テスト |
| [変更履歴](CHANGELOG.md) / [移行](docs/migration.md) | リリースと旧環境からの更新 |

## ライセンス・関連技術

Engineは[MITライセンス](LICENSE)です．バックエンド，学習済みモデル，素材には個別の利用条件があります．生成には[ARDY](https://github.com/nv-tlabs/ardy)，認識には[MG-MotionLLM](https://github.com/BizhuWu/MG-MotionLLM)，映像には[InstantHMR](https://github.com/Naturalpad-studio/InstantHMR)などを利用します．既定の映像モデルは `medium-commercial` です．詳細は各バックエンドと[WebConsole NOTICE](motion_api/ui/NOTICE.txt)を参照してください．
