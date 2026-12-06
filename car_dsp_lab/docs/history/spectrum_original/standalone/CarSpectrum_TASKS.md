# CarSpectrum タスク管理表

DPX-6100MD風のスペクトラムアナライザー再現を100%とした開発ロードマップです。  
GitHub上では、このファイルをリポジトリ直下の `TASKS.md` として管理する想定です。

## 進捗サマリー

| Phase | 内容 | 状態 |
|---|---|---|
| Phase 0 | 開発環境構築 | 完了 |
| Phase 1 | モックUI | 完了 |
| Phase 2 | DPX-6100MD風ビジュアル再現 | 実施中 |
| Phase 3 | リアルタイム音声解析 | 未着手 |
| Phase 4 | Bluetooth楽曲情報連携 | 未着手 |
| Phase 5 | テーマ・表示設定 | 未着手 |
| Phase 6 | ATOTO向けAndroid最適化 | 未着手 |
| Phase 7 | 品質確認・リリース準備 | 未着手 |

---

## Phase 0: 開発環境構築

- [x] Gitをインストール
- [x] GitHub CLIをインストール
- [x] GitHub CLIで認証
- [x] Flutter SDKをインストール
- [x] Flutter SDKをPATHへ追加
- [x] Android Studioをインストール
- [x] Android SDKをインストール
- [x] Android SDK Command-line Toolsをインストール
- [x] Android SDKライセンスを承認
- [x] Visual Studio Codeをインストール
- [x] Flutterプロジェクトを作成
- [x] `flutter doctor -v` で問題なしを確認
- [x] Chromeで起動確認
- [x] Windowsデスクトップで起動確認
- [x] GitHubリポジトリを作成して接続

### 完了条件

- [x] `flutter doctor -v` が `No issues found!` になる
- [x] `flutter devices` でWindows、Chrome、Edgeを認識する
- [x] Flutter標準デモ画面が正常に起動する

---

## Phase 1: モックUI

- [x] Flutter標準デモ画面を置き換え
- [x] ダミー曲名を表示
- [x] ダミーアーティスト名を表示
- [x] ダミー再生時間を表示
- [x] Bluetoothオーディオ表示を追加
- [x] DSP表示を追加
- [x] ランダム値によるスペアナアニメーションを実装
- [x] Chromeで動作確認
- [x] Windowsデスクトップで動作確認

### 現在のダミー表示

- ソース: `BT AUDIO`
- 曲名: `Running in the 90's`
- アーティスト: `MAX COVERI`
- 再生時間: `01:23 / 04:56`

### 推奨コミット

```text
feat: implement Phase1 DPX-6100MD mock UI
```

---

## Phase 2: DPX-6100MD風ビジュアル再現

### スペアナ表示

- [ ] 左右対称のスペアナ構成に変更
- [ ] 中央から左右へ広がるレイアウトを実装
- [ ] ピークホールドを実装
- [ ] ピークの下降速度を調整
- [ ] バーの上昇速度を調整
- [ ] バーの下降速度を滑らかにする
- [ ] 低域・中域・高域を意識したバー配置にする
- [ ] シアン、青、紫、赤系の段階的な配色を実装
- [ ] 発光グローを強化
- [ ] 非点灯セルを暗い青で表示
- [ ] 残像表現を追加
- [ ] フレームレートを安定化
- [ ] 画面サイズ変更時のレイアウト崩れを防止

### 中央DSP表示

- [ ] 中央DSPロゴを専用Widgetへ分離
- [ ] DSPメーター風アニメーションを追加
- [ ] 左右スペアナと中央表示のバランスを調整
- [ ] DIGITAL SIGNAL PROCESSOR表記を調整

### 曲情報表示

- [ ] 曲名表示を1行に収める
- [ ] 長い曲名のスクロール表示を実装
- [ ] アーティスト名の表示を調整
- [ ] 再生時間と総時間のレイアウトを調整
- [ ] 再生位置を示すプログレス表示を追加
- [ ] Bluetooth接続状態アイコンを追加
- [ ] 再生・一時停止状態を表示

### パネルデザイン

- [ ] 黒色ガラスパネル風の背景を実装
- [ ] 表示エリア内側のベゼルを追加
- [ ] ネオン発光のにじみを調整
- [ ] 反射・ハイライト表現を追加
- [ ] レトロカーオーディオ風フォントを検討
- [ ] フルスクリーン表示に対応
- [ ] 横画面レイアウトを優先して調整

### コード整理

- [ ] `main.dart` から画面Widgetを分離
- [ ] スペアナWidgetを分離
- [ ] 曲情報Widgetを分離
- [ ] DSP表示Widgetを分離
- [ ] 色・サイズ・速度を定数ファイルへ分離
- [ ] モックデータをモデルへ分離
- [ ] Widgetテストの土台を作成

### 推奨コミット

```text
feat: add mirrored spectrum and peak hold effects
```

またはPhase 2をまとめてコミットする場合:

```text
feat: implement Phase2 DPX-6100MD visual redesign
```

---

## Phase 3: リアルタイム音声解析

### 音声入力

- [ ] Web版で利用可能な音声入力方式を調査
- [ ] Windows版で利用可能な音声入力方式を調査
- [ ] Android版で利用可能な音声入力方式を調査
- [ ] マイク権限処理を実装
- [ ] 音声ストリームを取得
- [ ] 無音時の表示を定義
- [ ] 入力デバイス未接続時のエラー表示を実装

### FFT解析

- [ ] FFT方式を選定
- [ ] サンプリングレートを決定
- [ ] FFTサイズを決定
- [ ] 窓関数を適用
- [ ] 周波数帯域をバーへマッピング
- [ ] 対数スケールを検討
- [ ] 振幅を正規化
- [ ] ノイズフロアを調整
- [ ] 感度調整機能を追加
- [ ] スムージング処理を追加
- [ ] ピークホールドとFFT値を連動

### 性能確認

- [ ] Chromeでフレーム落ちを確認
- [ ] WindowsでCPU使用率を確認
- [ ] AndroidでCPU使用率を確認
- [ ] 長時間動作を確認
- [ ] 音声停止・再開時の挙動を確認

### 推奨コミット

```text
feat: add realtime FFT spectrum analyzer
```

---

## Phase 4: Bluetooth楽曲情報連携

### Androidメディア情報

- [ ] Android MediaSession連携方式を調査
- [ ] 必要なAndroid権限を整理
- [ ] 曲名を取得
- [ ] アーティスト名を取得
- [ ] アルバム名を取得
- [ ] 再生時間を取得
- [ ] 現在の再生位置を取得
- [ ] 再生・一時停止状態を取得
- [ ] 曲変更を検知
- [ ] メタデータ未取得時の代替表示を実装

### Bluetooth・CarPlay等の扱い

- [ ] Bluetooth経由で取得可能な情報を実機確認
- [ ] ATOTO側のメディア情報連携を実機確認
- [ ] CarPlay利用時に取得可能な情報を実機確認
- [ ] 接続方式ごとの差を整理
- [ ] 個人情報や権限に配慮した設計にする

### UI連携

- [ ] モック曲情報を実データへ置き換え
- [ ] 曲変更時のトランジションを追加
- [ ] 再生位置表示をリアルタイム更新
- [ ] 接続状態を画面へ反映

### 推奨コミット

```text
feat: integrate Android media metadata
```

---

## Phase 5: テーマ・表示設定

- [ ] DPX-6100MD風テーマを完成
- [ ] 明るさ調整を追加
- [ ] 発光強度調整を追加
- [ ] スペアナ感度調整を追加
- [ ] ピークホールド時間調整を追加
- [ ] バー本数を設定可能にする
- [ ] 配色プリセットを追加
- [ ] 設定を端末へ保存
- [ ] 初期設定へ戻す機能を追加

### 将来候補

- [ ] KENWOODブルー系テーマ
- [ ] Alpine風テーマ
- [ ] Pioneer風テーマ
- [ ] SONY Xplod風テーマ

### 推奨コミット

```text
feat: add spectrum visualization settings
```

---

## Phase 6: ATOTO向けAndroid最適化

- [ ] Android APKを生成
- [ ] ATOTOへAPKをインストール
- [ ] 横画面固定を実装
- [ ] フルスクリーン表示を実装
- [ ] システムUIの表示方針を決定
- [ ] タッチ操作を最適化
- [ ] 大画面向けに文字・ボタンサイズを調整
- [ ] 起動時間を確認
- [ ] スリープ復帰後の動作を確認
- [ ] Bluetooth再接続後の動作を確認
- [ ] バックグラウンド復帰時の動作を確認
- [ ] 車載環境での視認性を確認
- [ ] 夜間の眩しさを確認
- [ ] データ通信なしでも基本表示できるようにする

### 推奨コミット

```text
feat: optimize layout and runtime for ATOTO
```

---

## Phase 7: 品質確認・リリース準備

### 品質

- [ ] `flutter analyze` をエラーなしにする
- [ ] Widgetテストを追加
- [ ] 主要ロジックのテストを追加
- [ ] Chromeで動作確認
- [ ] Windowsで動作確認
- [ ] Androidで動作確認
- [ ] ATOTO実機で動作確認
- [ ] 画面サイズ別に表示確認
- [ ] 長時間連続動作を確認
- [ ] 例外発生時のログを確認

### GitHub・ドキュメント

- [ ] `README.md` を更新
- [ ] セットアップ手順を記載
- [ ] 実行方法を記載
- [ ] 対応プラットフォームを記載
- [ ] スクリーンショットを掲載
- [ ] デモ動画またはGIFを掲載
- [ ] ライセンスを決定
- [ ] 使用ライブラリとライセンスを整理
- [ ] 既知の問題を記載
- [ ] バージョン番号を決定
- [ ] リリースタグを作成

### 推奨コミット

```text
docs: add setup guide and release documentation
```

---

## v1.0 完成条件

このプロジェクトでは、スペアナ再現までを100%とします。以下をすべて満たした時点を `CarSpectrum v1.0` とします。

- [ ] DPX-6100MD風の黒色ガラスパネルUIを再現
- [ ] 左右対称スペアナを実装
- [ ] ピークホールドを実装
- [ ] ネオン発光と残像表現を実装
- [ ] リアルタイム音声入力に連動
- [ ] FFTによる周波数解析を実装
- [ ] ダミー曲情報から実曲情報へ切り替え可能
- [ ] 曲名・アーティスト・再生時間を表示
- [ ] Chromeで動作
- [ ] Windowsで動作
- [ ] Androidで動作
- [ ] ATOTOで横画面表示
- [ ] `flutter analyze` で重大な問題なし
- [ ] READMEとセットアップ手順を整備
- [ ] GitHub上にスクリーンショットまたは動作例を掲載

---

## 将来構想: v2.0以降

以下はスペアナ再現100%の範囲外とし、v1.0完了後に検討します。

- [ ] ECUロガーデータ受信
- [ ] Wi-Fi経由のTCP通信
- [ ] Wi-Fi経由のUDP通信
- [ ] RPM表示
- [ ] ブースト表示
- [ ] 水温表示
- [ ] スロットル開度表示
- [ ] DSP・イコライザー機能
- [ ] 音場プリセット
- [ ] 車両向け統合ダッシュボード

---

## 推奨フォルダ構成

```text
car_spectrum/
├─ android/
├─ assets/
│  ├─ fonts/
│  └─ images/
├─ docs/
│  ├─ architecture.md
│  ├─ design.md
│  └─ requirements.md
├─ lib/
│  ├─ models/
│  │  └─ track_info.dart
│  ├─ screens/
│  │  └─ spectrum_screen.dart
│  ├─ services/
│  │  ├─ audio_input_service.dart
│  │  └─ media_metadata_service.dart
│  ├─ theme/
│  │  └─ spectrum_theme.dart
│  ├─ widgets/
│  │  ├─ dsp_display.dart
│  │  ├─ spectrum_analyzer.dart
│  │  └─ track_information.dart
│  └─ main.dart
├─ test/
├─ web/
├─ windows/
├─ README.md
├─ TASKS.md
└─ pubspec.yaml
```

---

## Git運用メモ

### 変更確認

```powershell
git status
git diff
```

### タスク表を含めてコミット

```powershell
git add TASKS.md lib/main.dart
git commit -m "docs: add CarSpectrum development roadmap"
git push
```

### Phase 1とPhase 2初期実装をまとめてコミットする場合

```powershell
git add .
git commit -m "feat: implement Phase1-2 DPX-6100MD inspired spectrum mock"
git push
```

> コミット前に `git status` と `git diff --staged` で、意図しないファイルや機密情報が含まれていないことを確認してください。
