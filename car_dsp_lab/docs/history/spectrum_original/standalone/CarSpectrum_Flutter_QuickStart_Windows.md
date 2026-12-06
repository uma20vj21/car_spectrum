# CarSpectrum Flutter 開発環境 クイックスタート（Windows 11）

個人PCで `03.CarSpectrum` の Flutter / Android 開発環境を再構築するための手順です。  
対象: Windows 11、VS Code、Android Studio、Flutter stable、Android実機またはエミュレーター。

> [!IMPORTANT]
> この手順は個人PC向けです。会社PCでは、無料ソフトであっても会社のソフトウェア導入・私的利用・外部通信に関する規程を優先してください。

## 1. 必要なもの

### 必須

- Windows 11 64-bit
- インターネット接続
- 管理者権限
- 空き容量 20 GB 以上を推奨
- Git for Windows
- Visual Studio Code
- Flutter SDK（stable）
- Android Studio
- Android SDK Platform / Build-Tools / Platform-Tools / Command-line Tools

### 用途に応じて必要

- Android Emulator: PC上でAndroid端末を動かす場合
- Android実機とUSBケーブル: 実機で確認する場合
- Visual Studio Build Tools: Windowsデスクトップ版もビルドする場合
- Chrome: Flutter Web版も確認する場合
- GitHub CLI (`gh`): GitHubをコマンド操作する場合。Flutter開発自体には必須ではありません

### 個別インストール不要

- Dart SDK: Flutter SDKに含まれるため、通常は別途インストール不要
- JDK: Android Studio同梱のランタイムを使用できるため、通常は別途インストール不要

---

## 2. WinGetの確認

PowerShellを開いて実行します。

```powershell
winget --version
```

認識されない場合は、Microsoft Storeの **アプリ インストーラー（App Installer）** を更新またはインストールし、PowerShellを開き直します。

---

## 3. 基本ツールのインストール

管理者PowerShellで実行します。

```powershell
winget install --id Git.Git -e
winget install --id Microsoft.VisualStudioCode -e
winget install --id Google.AndroidStudio -e
winget install --id GitHub.cli -e
```

`GitHub.cli` は任意です。インストール確認:

```powershell
git --version
code --version
gh --version
```

> [!NOTE]
> `winget install Flutter.Flutter` は、WinGet検索結果にFlutter SDK本体がない環境では使用できません。`winget search flutter` に表示される多くの項目は、Flutterで作られたアプリや補助ツールであり、Flutter SDK本体ではありません。

---

## 4. Flutter SDKのインストール

### 推奨: VS CodeのFlutter拡張機能から導入

1. VS Codeを起動
2. 拡張機能画面で **Flutter** を検索
3. 発行元が **Dart Code** のFlutter拡張機能をインストール
4. `Ctrl + Shift + P`
5. `Flutter: New Project` を実行
6. SDKが未導入なら **Download SDK** を選択
7. SDKの保存先を指定
8. **Add SDK to PATH** が表示されたら実行
9. VS CodeとPowerShellをすべて閉じて開き直す

### 代替: 公式SDKを手動展開

1. Flutter公式サイトからWindows用stable SDKを取得
2. 書き込み可能で、空白・特殊文字・高い権限を必要としない場所へ展開

例:

```text
C:\src\flutter
```

3. ユーザー環境変数 `Path` に次を追加

```text
C:\src\flutter\bin
```

4. PowerShellを開き直して確認

```powershell
flutter --version
flutter doctor
```

`C:\Program Files` 配下や、管理者権限が必要な場所への展開は避けます。

---

## 5. Android Studioの初回セットアップ

1. Android Studioを起動
2. 利用統計の送信は任意。送信しない場合は **Don't send**
3. Setup Wizardを進める
4. Android SDK関連のライセンスを確認し、同意する場合は各項目で **Accept**
5. SDKコンポーネントのインストールを完了

### SDK Managerで確認する項目

Android StudioのWelcome画面から:

```text
More Actions > SDK Manager
```

プロジェクトを開いている場合:

```text
Tools > SDK Manager
```

`SDK Platforms` タブ:

- Flutter公式セットアップページで指定されるAndroid API Level

`SDK Tools` タブ:

- Android SDK Build-Tools
- Android SDK Command-line Tools
- Android Emulator
- Android SDK Platform-Tools
- CMake
- NDK (Side by side)

必要な項目にチェックを入れ、`Apply` で導入します。

---

## 6. FlutterにAndroid SDKを認識させる

通常のSDK保存先:

```text
C:\Users\<ユーザー名>\AppData\Local\Android\Sdk
```

存在確認:

```powershell
Get-ChildItem "$env:LOCALAPPDATA\Android\Sdk"
```

FlutterがSDKを見つけられない場合:

```powershell
flutter config --android-sdk "$env:LOCALAPPDATA\Android\Sdk"
```

Androidライセンスを確認して承認:

```powershell
flutter doctor --android-licenses
```

内容を確認し、同意する項目に `y` を入力します。

最終確認:

```powershell
flutter doctor -v
```

Androidアプリ開発に必要な主な項目が `[✓]` になれば準備完了です。

---

## 7. VS Codeの拡張機能

VS Codeの拡張機能画面から次を導入します。

- Flutter（発行元: Dart Code）
- Dart（通常はFlutter拡張機能と一緒に導入）

コマンドで入れる場合:

```powershell
code --install-extension Dart-Code.flutter
code --install-extension Dart-Code.dart-code
```

---

## 8. CarSpectrumプロジェクトの作成

PowerShellで作業フォルダへ移動します。

```powershell
cd "$HOME\Documents\my_App"
flutter create --org com.example --platforms=android,windows,web 03_car_spectrum
cd 03_car_spectrum
code .
```

> Flutterのプロジェクト名は小文字の `snake_case` が安全です。既存フォルダ名が `03.CarSpectrum` でも、Flutterプロジェクト名には `03_car_spectrum` のような形式を使用します。

依存関係取得:

```powershell
flutter pub get
```

静的解析:

```powershell
flutter analyze
```

利用可能な端末確認:

```powershell
flutter devices
```

起動:

```powershell
flutter run
```

端末を明示する場合:

```powershell
flutter run -d chrome
flutter run -d windows
```

Android端末名は `flutter devices` の結果に表示されたIDを指定します。

---

## 9. Android実機で確認する場合

1. Android端末の「開発者向けオプション」を有効化
2. 「USBデバッグ」を有効化
3. データ通信対応USBケーブルでPCと接続
4. 端末側に表示されるUSBデバッグ許可を確認
5. PowerShellで確認

```powershell
adb devices
flutter devices
```

`unauthorized` の場合は、端末側の許可ダイアログを確認します。

---

## 10. Android Emulatorを使う場合

1. Android Studioを起動
2. `Device Manager` を開く
3. 仮想デバイスを作成
4. システムイメージをダウンロード
5. エミュレーターを起動
6. `flutter devices` で認識を確認
7. `flutter run` を実行

エミュレーターが起動しない場合は、Windowsの仮想化機能、BIOS/UEFIの仮想化設定、メモリ容量を確認します。

---

## 11. 最終チェックリスト

```powershell
winget --version
git --version
code --version
flutter --version
flutter doctor -v
flutter devices
```

- [ ] Gitが認識される
- [ ] VS Codeが起動する
- [ ] Flutter stableが認識される
- [ ] Android SDKが認識される
- [ ] Android licensesが承認済み
- [ ] Flutter / Dart拡張機能が導入済み
- [ ] Android実機またはエミュレーターが認識される
- [ ] `flutter analyze` が重大エラーなしで完了する
- [ ] `flutter run` でサンプルアプリが起動する

---

## 12. よくあるエラー

### `winget` が認識されない

- App Installerが未導入または未更新
- PowerShellを開き直していない
- Windowsのアプリ実行エイリアスやPATHが正しくない

### `winget install Flutter.Flutter` で見つからない

Flutter SDK本体がWinGetソースに存在しないため、VS CodeのFlutter拡張機能またはFlutter公式SDKを使用します。

### `Unable to locate Android SDK`

```powershell
flutter config --android-sdk "$env:LOCALAPPDATA\Android\Sdk"
flutter doctor -v
```

SDKフォルダ自体が存在しない場合は、Android StudioのSDK ManagerからSDKと各ツールをインストールします。

### `cmdline-tools component is missing`

Android Studioの:

```text
SDK Manager > SDK Tools > Android SDK Command-line Tools
```

をインストールします。

### `Android license status unknown`

```powershell
flutter doctor --android-licenses
flutter doctor -v
```

### コマンドをインストール後も認識しない

- PowerShellとVS Codeをすべて閉じて開き直す
- `where.exe flutter` などで実行ファイルの場所を確認
- PATHを確認

```powershell
where.exe flutter
where.exe git
$env:Path -split ';'
```

---

## 13. 更新

```powershell
flutter upgrade
flutter doctor -v
winget upgrade --id Git.Git -e
winget upgrade --id Microsoft.VisualStudioCode -e
winget upgrade --id Google.AndroidStudio -e
```

Android StudioおよびAndroid SDKは、Android Studio内の更新機能とSDK Managerでも確認します。

---

## 14. 公式リファレンス

- [Flutterをインストールする](https://docs.flutter.dev/install)
- [WindowsでAndroid向けFlutter開発環境を設定する](https://docs.flutter.dev/platform-integration/android/setup)
- [Android Studioをダウンロードする](https://developer.android.com/studio)
- [Android SDK利用条件](https://developer.android.com/studio/terms)
- [Visual Studio Codeをダウンロードする](https://code.visualstudio.com/download)
- [Git for Windows](https://git-scm.com/downloads/win)

---

## 最短コマンドまとめ

```powershell
winget install --id Git.Git -e
winget install --id Microsoft.VisualStudioCode -e
winget install --id Google.AndroidStudio -e

# Flutter SDK導入とPATH設定後
flutter --version
flutter config --android-sdk "$env:LOCALAPPDATA\Android\Sdk"
flutter doctor --android-licenses
flutter doctor -v

cd "$HOME\Documents\my_App"
flutter create --org com.example --platforms=android,windows,web 03_car_spectrum
cd 03_car_spectrum
code .
flutter pub get
flutter analyze
flutter devices
flutter run
```
