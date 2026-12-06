# 開発ドキュメント

2026-10-14時点の正式な本体はcar_dsp_lab。UI・DSPともこの中を編集する。

## 現行の仕様・手順

| 資料 | 内容 |
| --- | --- |
| [アプリ仕様書](specifications/APP.md) | 操作、DSP・EQ、ラジオ、表示、対応範囲 |
| [スペアナの追従速度](specifications/SPECTRUM_RESPONSE_20261201.md) | 「感度」で音に反応する速さを5段階から選ぶ。3機種で設定を共有 |
| [プログラム仕様書](specifications/PROGRAM.md) | MVC、起動・通信・音声経路、保存、編集先 |
| [Windows開発手順](development/WINDOWS.md) | 起動、環境、ビルド、ログ |
| [DPX-9000MJ試作画面](development/DPX9000_REFERENCE.md) | 本体からの起動、赤枠・バー表示、Windows内部音声・試験音・WAV、検証範囲 |
| [DPX-9000MJ書体・表示演出の仕様](specifications/DPX9000_FONT_AND_EFFECTS.md) | 合意済みの実装と校正結果。コマ送り、起動・ソース切替、13スペアナ、EQと未確定事項 |
| [DPX-9000MJ表示演出の操作](DPX9000_EFFECTS_README.md) | 共通書体、起動・SRC・13モード・表示用EQ、本体連動、時計、WHT-2山形／WHT-10バー |
| [DPX-9000MJ起動演出の修正](specifications/DPX9000_OPENING_20261118.md) | 追加録画の時間、全体の点灯・消灯、通常表示の復帰 |
| [Dimension Roomの無音待機](specifications/DPX9000_DIMENSION_ROOM_IDLE.md) | 赤い台形の床、無音と入力音の切替 |
| [Dragonの現在の動作と確認方法](DRAGON_X_README.md) | Bの発光幅、白の60Hz〜16kHz・保持なしの反応、空きの保持、再現精度の残課題 |
| [Dragonの訂正仕様](specifications/DRAGON_REALTIME_IMPLEMENTATION_20261117.md) | 承認されたB幅とリアルタイム反応、動画から推定する項目、比較条件 |
| [Dragonのソース説明](development/DRAGON_X_SOURCE.md) | 初学者向けのFFT入力・23列の点灯表・描画・検証の流れ |
| [Dragon白帯のドット飛びの修正結果](../reports/reference_9000/dragon_white_dots_20261117/RESULTS.md) | 保持なしを維持した周波数解析、同じ音声での比較、本体での確認 |
| [DPX-9000MJ実画面レビュー後の修正仕様](specifications/DPX9000_VISUAL_REVIEW_REVISION.md) | 合意済み。EQ太字、HDロゴ・地図、赤白格子、60Hz・輝度、ワイプ、右→左のチーター、CD/MD表示削除 |
| [DPX-9000MJ切替・中央起動・Drivingの修正](specifications/DPX9000_TRANSITION_OPENING_DRIVING.md) | 承認済み。地図混入の除去、斜線の保持、中央の欠けとDriving、PC音声・実画面の検証 |
| [DPX-9000MJ表示演出のソース](development/DPX9000_EFFECTS_SOURCE.md) | 初学者向けの状態・点灯表・時間・書体・親子通信・検証の説明 |
| [DPX-9000MJ本体状態の通信仕様](specifications/DPX9000_PARENT_PROTOCOL.md) | EQ・DSP状態、互換フィールド、型検査、重複・切断処理 |
| [DPX-910MD試作画面](development/DPX910_REFERENCE.md) | 設定での機種選択、18×26セル、10モード、情報表示、実機との重ね合わせ |
| [DPX-910MD文字の書体・大きさ統一](DPX910_UNIFIED_TEXT_README.md) | 最新の上部文字。EQと同じ書体、FM2の大きさ、時計と時間枠の共通化 |
| [文字統一のソース説明](development/DPX910_UNIFIED_TEXT_SOURCE.md) | 共通字形、21行の点灯表、配置、枠、再生成と検証 |
| [文字統一の仕様](specifications/DPX910_UNIFIED_TEXT.md) | 文字サイズ・書体の修正と囲み枠を残す合意 |
| [DPX-910MD指定画像への刷新](DPX910_SELECTED_SKIN_README.md) | 最新の通常画面。選択画像の固定表示、動く文字・スペアナ、DSP連動 |
| [指定画像の描画ソース説明](development/DPX910_SELECTED_SKIN_SOURCE.md) | 画像部品と状態の分離、座標測定、直接拡縮、再生成と検証 |
| [指定画像の合意済み仕様](specifications/DPX910_SELECTED_IMAGE_SKIN.md) | 今回の画像を基準にする範囲、上部文字の継続、比較条件 |
| [DPX-910MD数字・DSP表示](DPX910_DIGITS_DSP_README.md) | 上部だけのドット文字、数字0～9、連続した固定文字、本体DSPとの連動 |
| [数字・DSP表示のソース説明](development/DPX910_DIGITS_DSP_SOURCE.md) | 初学者向けの字形生成・用途別の校正・状態連携・検証 |
| [数字・DSP表示の要求仕様](specifications/DPX910_DIGITS_DSP_REVISION.md) | 合意済みの修正範囲と完成条件 |
| [文字99%・ドット寸法の追加仕様](specifications/DPX910_CHARACTER_99_ADDENDUM.md) | 合意済みの新基準、未確定字形の扱い、採否確認 |
| [字形の対照表と校正案](../reports/reference_910/characters_99/PROPOSAL.md) | 数字の候補・全字形の幅と高さ、仮採用の対象 |
| [本体状態の内部通信仕様](specifications/DPX910_PARENT_PROTOCOL.md) | DSP状態の型・送信条件・親子終了・エラー処理 |
| [DPX-910MD現行の数値・文字](DPX910_RESTORED_CHAPARRAL_README.md) | 数値の正本画像、Chaparral Pro、DSP連動、開き直し方 |
| [現行の文字描画ソース説明](development/DPX910_RESTORED_CHAPARRAL_SOURCE.md) | 数値配置と点灯表の分離、再生成、画素比較、初学者向け解説 |
| [現行の描画仕様](specifications/DPX910_RESTORED_CHAPARRAL.md) | ユーザーが指定した正本とフォント、比較条件 |
| [DPX-910MD英字・写真の画質修正](DPX910_DISPLAY_QUALITY_README.md) | Chaparralの線の修正、写真の輪郭保持、高解像度での直接表示 |
| [英字・写真のソース説明](development/DPX910_DISPLAY_QUALITY_SOURCE.md) | 初学者向けの細線化、写真部品、拡大縮小、画像比較とテスト |
| [英字・写真の合意済み仕様](specifications/DPX910_FONT_SKIN_QUALITY.md) | 適用経路、画質改善、正本、比較条件 |
| [DPX-910MD時計表示の操作](DPX910_CLOCK_README.md) | 時計マーク、AM／PM付き12時間表示、DISPによる切替 |
| [DPX-910MDの1ドット文字](DPX910_SINGLE_DOT_README.md) | 上部だけの1ドット表示、時計の土台と消灯枠、開き直し方 |
| [1ドット文字の要求仕様](specifications/DPX910_SINGLE_DOT_TEXT.md) | 合意した範囲と完成条件、画像比較と線幅検査 |
| [1ドット文字のソース説明](development/DPX910_SINGLE_DOT_SOURCE.md) | 上部字形生成、連続した固定文字、時計の点灯表、検証方法を初学者向けに説明 |
| [DPX-910MD時計表示の要求仕様](specifications/DPX910_CLOCK_FONT_REVISION.md) | 合意した表示内容、画像比較の90%基準、完成判定 |
| [DPX-910MD文字・時計表示のソース説明](development/DPX910_CLOCK_SOURCE.md) | 初学者向けの処理の流れ、字形データ、高さの校正、再生成とテスト |
| [DPX-910MD提供設計書](specifications/DPX-910MD_Pygame_design.md) | 調査資料に基づく要件と、実機仕様・近似値・未確認事項の区分 |
| [DPX-9000MJ上部キャラクター画面設計](specifications/DPX9000_CHARACTER_DESIGN.md) | ドット・絵柄・動画の調査、Pygame実装、形状比較・実音声・処理時間の検証 |
| [Androidエミュレーター手順](development/ANDROID_EMULATOR.md) | 起動・確認APK導入、絶対パス、エラー対応 |
| [Android本体の導入・開発](development/ANDROID_APP.md) | 本体APK、起動・操作、対応範囲、ビルド |
| [Android音楽アプリ連携](development/ANDROID_MUSIC.md) | Apple Music/Spotify、バックグラウンド、外部EQ、タッチ操作と改善候補 |
| [Android外部音声の処理](development/ANDROID_EXTERNAL_AUDIO.md) | 端末出力DSP、実スペアナ、権限、ホームアイコン、端末依存の範囲 |
| [Android音源間のDSP完全共通化案](development/ANDROID_EXACT_DSP_OPTIONS.md) | 再生音取得、PC転送、システムDSP、外部機器と条件 |
| [Android共通DSPの導入・検証](development/ANDROID_SYSTEM_DSP.md) | 専用AVD、共通カーネル、起動・復元、休止と出力経路 |
| [Android 13〜17対応調査](development/ANDROID_COMPATIBILITY.md) | 基本アプリとシステム音声の対応範囲、試験と残項目 |
| [Androidアプリ内再生・MusicKit](development/ANDROID_IN_APP_AUDIO.md) | 共通DSPプレーヤー、提供SDK、Apple側の設定と未検証事項 |
| [Androidの軽量化・実機確認](development/ANDROID_PERFORMANCE.md) | GPU、低解像度、Quick Boot、release APK、実機USB導入 |
| [Android本体開発の次の手順](development/ANDROID_NEXT.md) | UI、ラジオ、DSP、サービス、実機確認 |
| [テスト手順](development/TESTING.md) | 共通入口、テストと実音検証の区別 |
| [ネイティブDSP](development/NATIVE_DSP.md) | DLL、FIR、C/C++、ビルド |
| [整理結果](../reports/organization/RESULTS.md) | 移動・削除・保持したもの、検証結果 |

## 調査・過去の記録

- [実機調査](DPX770_RESEARCH.md)、[EQ監査](EQ_AUDIT_20261010.md)、[DSP調整](DSP_CONTROLS_20261011.md)
- [ネイティブラジオ・音量補正](NATIVE_RADIO_20261013.md)、[日本語表示](RADIO_TEXT_20261013.md)
- [Android移植調査](ANDROID_PLAN_20261014.md)、[環境構築記録](ANDROID_SETUP_20261014.md)
- [構成の詳細](ARCHITECTURE.md)
- history/spectrum_original/rootとstandalone: 旧プロジェクトの資料を集約。作成当時の記録であり、現行の編集先・操作は上の現行仕様書を参照する。

説明書PDF・参照画像はdocs、生成画像・測定結果はreports、実行ログはlogsに置く。
