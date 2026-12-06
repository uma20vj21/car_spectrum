# VS Code で CarSpectrum をビルド・実行する手順

対象パス:

```
C:\Users\N208121\Desktop\My_proj\00_self_imp_proj\11.CarSpectrum
```

---

## 0. 前提の理解（重要）

VS Code の **Extension Pack for Java は Android 開発用ではありません。**
Android アプリは次の流れで動かします。

```
Gradle でビルド  →  APK 生成  →  adb で実機へ転送  →  起動
```

VS Code は「コードを書く＋ターミナルから Gradle/adb を叩く」役割です。
できること / できないことは以下のとおり。

| 項目 | VS Code |
|---|---|
| コード編集・補完 | ○ |
| Gradle ビルド | ○ |
| 実機インストール・起動 | ○（adb） |
| logcat 確認 | ○ |
| レイアウトのプレビュー | ×（XML を手書き） |
| エミュレータ GUI | ×（別途起動が必要） |
| ブレークポイントデバッグ | △（設定が手間） |

**Phase1 のスペアナ調整（バーの動きの追い込み）は実機で見るのが本番**なので、
VS Code + 実機 ATOTO の組み合わせで十分成立します。

---

## 1. JDK 17 を入れる

```powershell
winget install Microsoft.OpenJDK.17
```

確認:

```powershell
java -version
```

`17.x` と出れば OK。

---

## 2. Android SDK を入れる（Android Studio 無しの場合）

1. [Android コマンドラインツール](https://developer.android.com/studio#command-line-tools-only) をダウンロード
2. 展開して次の構成に配置

```
C:\Android\sdk\cmdline-tools\latest\bin\sdkmanager.bat
```

3. 必要コンポーネントを取得

```powershell
cd C:\Android\sdk\cmdline-tools\latest\bin
.\sdkmanager.bat "platform-tools" "platforms;android-34" "build-tools;34.0.0"
.\sdkmanager.bat --licenses
```

4. 環境変数を設定

```powershell
setx ANDROID_HOME "C:\Android\sdk"
setx PATH "$env:PATH;C:\Android\sdk\platform-tools"
```

**PowerShell を開き直してから** 確認:

```powershell
adb version
```

> 既に Android Studio が入っているなら SDK は
> `C:\Users\N208121\AppData\Local\Android\Sdk` にあります。そちらを指定してください。

---

## 3. local.properties を作る

プロジェクト直下に **`local.properties`** を新規作成します。

```
C:\Users\N208121\Desktop\My_proj\00_self_imp_proj\11.CarSpectrum\local.properties
```

中身（バックスラッシュは 2 個重ねる）:

```properties
sdk.dir=C\:\\Android\\sdk
```

このファイルは環境依存なので Git には入れません（`.gitignore` 済み）。

---

## 4. Gradle Wrapper を生成する

配布 zip には `gradlew.bat` と wrapper の jar が入っていません。
一度だけ Gradle 本体で生成します。

```powershell
winget install Gradle.Gradle
```

PowerShell を開き直してから:

```powershell
cd C:\Users\N208121\Desktop\My_proj\00_self_imp_proj\11.CarSpectrum
gradle wrapper --gradle-version 8.7
```

これで `gradlew.bat` / `gradle\wrapper\gradle-wrapper.jar` が生成され、
以降は Gradle 本体が無くても `.\gradlew.bat` だけで動きます。

---

## 5. 社内プロキシ設定（必要な場合）

`gradle.properties` に追記します。依存ライブラリの取得で失敗する場合のみ。

```properties
systemProp.http.proxyHost=proxy.nissan.co.jp
systemProp.http.proxyPort=8080
systemProp.https.proxyHost=proxy.nissan.co.jp
systemProp.https.proxyPort=8080
```

ホスト名・ポートは実際の社内設定に合わせてください。

---

## 6. VS Code でフォルダを開く

**ワークスペースのルートを `11.CarSpectrum` にしてください。**
`00_self_imp_proj` 全体を開いたままだと Gradle 拡張がプロジェクトを認識しません。

```powershell
code C:\Users\N208121\Desktop\My_proj\00_self_imp_proj\11.CarSpectrum
```

推奨拡張:

| 拡張 | 用途 |
|---|---|
| Extension Pack for Java | Java 補完・エラー表示 |
| Gradle for Java | Gradle タスクを GUI 実行 |

---

## 7. ビルドする

VS Code のターミナル（Ctrl + `）で:

```powershell
.\gradlew.bat assembleDebug
```

成功すると APK がここに出ます。

```
app\build\outputs\apk\debug\app-debug.apk
```

初回は依存ダウンロードで 5〜10 分かかります。

---

## 8. ATOTO 実機へ入れる

### A. USB デバッグで直接入れる（開発中はこちら）

1. ATOTO 側で「設定 → システム → ビルド番号を 7 回タップ」→ 開発者オプション有効化
2. 「USB デバッグ」を ON
3. PC と USB 接続
4. 接続確認

```powershell
adb devices
```

5. インストール＋起動

```powershell
.\gradlew.bat installDebug
adb shell am start -n com.example.carspectrum/.MainActivity
```

### B. APK を USB メモリで持ち込む（車載据付後はこちら）

`app-debug.apk` を USB メモリにコピーし、ATOTO のファイルマネージャから開いて
「提供元不明のアプリ」を許可してインストール。

---

## 9. VS Code のタスクから実行する

`.vscode\tasks.json` を同梱しています。
**Ctrl + Shift + P → 「タスクの実行」** から選べます。

| タスク名 | 内容 |
|---|---|
| Android: Debug APK ビルド | `assembleDebug`（Ctrl + Shift + B） |
| Android: 実機へインストール | `installDebug` |
| Android: インストール＋起動 | インストール後に自動起動 |
| Android: ログ監視 (logcat) | SpectrumEngine のログを追う |
| Android: クリーン | `clean` |

---

## 10. 動作確認のチェックポイント

1. アプリ起動 → マイク権限のダイアログで「許可」
2. 音を鳴らす（`res/raw/test_tone.mp3` を置くか、別アプリで再生）
3. 13 本のバーが上下する
4. 白いピーク点が保持後に落ちてくる

**バーが全く動かない場合**は Visualizer のセッション取得に失敗しています。
logcat で確認してください。

```powershell
adb logcat -s SpectrumEngine:*
```

`Visualizer 初期化失敗` が出ていたら、`MainActivity.startCapture()` の
`engine.start(0)`（システムミックス）が機種側で拒否されています。
この場合は `res/raw/test_tone.mp3` を置いて自前プレイヤー方式に寄せてください。

---

## つまずきやすい点まとめ

| 症状 | 原因 | 対処 |
|---|---|---|
| `SDK location not found` | local.properties が無い | 手順 3 |
| `gradlew.bat が認識されません` | wrapper 未生成 | 手順 4 |
| 依存が落ちてこない | 社内プロキシ | 手順 5 |
| Gradle 拡張が反応しない | 開いたフォルダが上位階層 | 手順 6 |
| `adb devices` に出ない | USB デバッグ未許可 / ケーブルが給電専用 | 手順 8-A |
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | 旧版が残存 | `adb uninstall com.example.carspectrum` |
