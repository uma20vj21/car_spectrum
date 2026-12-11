# Windows版の起動・開発

通常起動はMyprojまたはcar_dsp_lab内のrun_windows.vbs。どちらも同じアプリを起動する。通常起動でビルドやpip installは行わない。

起動時は表示に必要な処理を先に読み込みます。音声ファイルの変換、ラジオの音量調整、PC再生のEQや音場に使う処理は、それぞれが動き始めると読み込みます。保存した表示機種で描画を開始し、9000MJの起動演出は最初の音声入力の準備が済んでから再生します。[起動待ち時間の短縮](../specifications/WINDOWS_STARTUP_SPEED.md)

## 開発環境

64bit Python 3.11以上、Flutter、Visual Studio C++ビルドツールを使用。このPCでは既存.venvとC:/src/flutterを使う。Python依存はpyproject.tomlを編集し、car_dsp_lab直下から適用する。

```powershell
.venv/Scripts/python.exe -m pip install -e ".[dev]"
```

UIはsrc/car_dsp_lab/views/spectrum、DSPはPythonのprocessingとnativeを編集する。旧プロジェクトを編集しても通常起動へは反映されない。

## ビルド

現在位置に依存しないコマンド:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\build_windows.ps1"
```

リポジトリ直下の `build_windows.ps1` は `car_dsp_lab/scripts/windows/build_windows.ps1` を呼び出す。音声DLL、メディアブリッジ、UIをビルドしてbin/windowsへ配置する。使用中の実行ファイルを更新する際は、先にアプリを通常の終了操作で閉じる。

### 画面だけを更新する

`run_windows.vbs` は `bin/windows/` にあるビルド済みの画面を起動する。Gitで `DPX-770MD(仮)` を含む変更を取り込んだあと、起動に使うリポジトリの直下で次を一度実行する。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build_windows.ps1 -FrontendOnly -SkipTests
```

ビルド完了後に同じフォルダーの `run_windows.vbs` を開き、機器／設定 → スペアナ／表示 → スペアナイメージ変更で `DPX-770MD(仮)` を選ぶ。

ASCIIの一時パスとプラグインのリンクを補助スクリプトが準備する。ログはwindows_build.log、audio_build.log、media_build.log。テストは[共通入口](TESTING.md)を使う。

## ログ・保持するもの

起動失敗はlogs/startup.log、画面側はfrontend.log、Python側はbackend.logを確認する。backupsには設定・EQ・ログイン状態もある。bin、resources、.venv、必要な外部ソフトをキャッシュ扱いで削除しない。
