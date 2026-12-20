# 旧環境からの移行

[README](../README.md) · [通常の更新手順](setup.md#既存環境の更新) · [CHANGELOG](../CHANGELOG.md)

## v0.16.0以降の行動制御

Behavior v1は廃止済みです．自律行動・立位復帰を使うクライアントはbehavior-v2に対応している必要があります．確認の基準はFusionVRM v0.48.0とMotionAI-DotNet v0.5.0です．Pose Stream v1（`version: 1`），姿勢認識，従来のファイルAPIは引き続き利用できます．詳細は [Behavior v2](behavior-v2.md) と [Pose Stream v1](pose-stream-v1.md) を参照してください．

## Composeプロジェクト名の変更

既定名は `vrm-motion-engine` です．旧名で稼働中の環境は，更新前に `docker compose ls` で確認し，`.env` の `COMPOSE_PROJECT_NAME` を実際の旧プロジェクト名に設定すると既存コンテナ・ボリュームを引き継げます．旧名を推測で設定しないでください．新しい名前に変更する場合は旧プロジェクトを停止し，必要な設定・モデルボリュームを移行し，動作確認まで旧データを残してください．`down -v` を実行しないでください．

## 古い設定ファイル

`.env` は上書き不要です．`VIDEO_ENABLED` が未設定の場合のURLベースの判定と旧Compose真偽値表記は維持します．旧音声YAML（`voice-config/config.yaml`）は読み込まれないため，必要な設定を `.env` または統合設定に移してください．秘密情報保護のため旧ディレクトリはGit管理対象外です．管理者キーの追加と保存済み設定の優先順位は [統合設定](configuration.md) を参照してください．

## 旧開発ZIP

現行の標準はGitクローンと固定サブモジュールです．旧ZIP専用の登録手順は廃止しました．Git参照がないソースアーカイブだけを使ってDockerビルドしないでください．新規クローンへ必要な設定とモデルを引き継ぎ，未コミットの変更が必要なら差分として適用します．過去の記録は [歴史資料](history/integration-notes-v0.8.md) に残しています．
