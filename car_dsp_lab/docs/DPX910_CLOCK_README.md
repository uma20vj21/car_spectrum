# DPX-910MD 時計表示の操作

時計の書体と大きさは[上部文字の統一](DPX910_UNIFIED_TEXT_README.md)に更新しています。時計の操作方法は継続します。

> 現行方式は、数値がユーザー指定のrestored aid正本、英字・記号がChaparral Proです。docs/DPX910_RESTORED_CHAPARRAL_README.md と reports/reference_910/canonical_chaparral/RESULTS.md を参照してください。以下にある旧近似方式・仮採用案・旧測定値は履歴です。


2026-11-06。現在の1ドット表示は**上部情報表示だけ**です。数字は新しい0～9の資料へ合わせました。時計の静止マーク、1ドット厚の土台と1ドット幅の消灯枠は維持しています。[現行の操作説明](DPX910_DIGITS_DSP_README.md)と[比較結果](../reports/reference_910/digits_dsp/RESULTS.md)を参照してください。

## 開き方

1. `run_windows.vbs` から本体を起動する。
2. 「機器／設定」→「スペアナ／表示」で、試作画面を「DPX-910MD」にして開く。
3. 試作画面で「CD」を選ぶ。
4. 「DISP」を押して時計へ進む。CDの初期画面から5回で時計になる。TUNERは初期画面から2回、MDは3回。

EQ調整中のDISPは表示パターンの切替になるため、時計へ進めるときはEQ調整を終了する。

## 時計画面

左にソース名、中央付近に時計マーク、右にAM／PMと時刻を表示する。時刻はPCの現在時刻で、AMは午前、PMは午後。午前0時はAM12:00、正午はPM12:00。時計マークは表示モードを示す静止した図形。

「電源」でAll Offにした場合も時計を表示し、ソース名は空欄にする。「音量表示 −／＋」で一時的にVolume表示になり、その後時計に戻る。これは試作内の表示用操作であり、Windowsの音量変更ではない。

時計に切り替えても、PC音声の取り込みやスペアナの設定は変わらない。「Space 表示停止」は画面の表示を止める確認用操作。再開すると現在時刻へ追いつく。

## 参考と確認範囲

ユーザー添付の303×26pxの実機画像を元にする。[拡大・ノイズ除去画像](../reports/reference_910/clock_revision/clock_enhanced.png)は内蔵image_genで作成した補助画像。細部には生成補完が含まれるため、元画像も残し、両方で確認する。

元画像にないPM表示や別ソースの字形は近似。時計の針を実際の時刻に合わせて動かす仕様ではない。元画像との[照合結果](../reports/reference_910/single_dot/verification.json)と[重ね合わせ](../reports/reference_910/single_dot/clock_photo_overlay.png)を保存する。

## 不具合の記録

起動・表示の記録は `logs/reference_910.log`。起動直後の記録は `logs/reference_910_startup.log`。問題があれば、選んだソース、DISPの状態、表示されない文字やマークを確認する。

ソースの仕組みは[初学者向けの説明](development/DPX910_CLOCK_SOURCE.md)を参照。
