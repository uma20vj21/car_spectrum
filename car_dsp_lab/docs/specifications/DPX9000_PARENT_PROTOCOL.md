# DPX-9000MJ 本体状態の内部通信仕様

`display_9000` には表示用の整数 `spectrum_response`（1〜5）を任意で含められます。親から起動した試作画面では、本体の「追従速度」の変更を次の受信時に適用します。従来の送信元からこの項目を受け取らずに起動した場合の標準は4です。

2026-11-12 / version 1（既存形式を維持）。Windows本体から試作画面への標準入力パイプです。外部のネットワークAPIやDBは追加しません。

## メッセージ

UTF-8のJSONを1行ずつ送ります。

```json
{"event":"display_9000","version":1,"dsp_enabled":false,"eq":{"name":"User","gains":[0,1.5,-3,0,0,0,0,0,0],"enabled":true},"playback":{"known":false,"playing":false,"position_s":0}}
```

| 項目 | 型・条件 | 意味 |
| --- | --- | --- |
| event | 固定文字列`display_9000` | 9000MJの表示状態 |
| version | 整数1。bool不可 | メッセージの版 |
| dsp_enabled | bool | 本体DSPの有効状態。比較バイパスを反映 |
| sound_field | 省略可。既知の音場キー文字列 | 本体`Settings.preset_key`。`k_club`がClub Disco、`k_disco`はDisco |
| eq.name | Rock／Pops／Dance／Vocal／Flat／User | 本体のEQモード |
| eq.gains | 有限な数値9個、各−12～12、bool不可 | 60／120／250／500／1k／2k／4k／8k／16kHzの実際のdB値 |
| eq.enabled | bool | EQの有効状態。比較バイパスを反映 |
| playback.known | bool | 本体が位置を把握するファイル再生か |
| playback.playing | bool | 本体プレーヤーの再生状態 |
| playback.position_s | 有限な数値0～864000、bool不可 | 本体ファイル再生位置。送信は整数秒単位 |

2026-11-08の表示修正で9000MJのCD／MD／DISC-CHと仮の再生時間ページを削除したため、9000MJは`playback`の値を表示へ反映しません。version 1の送信側との互換性のため、受信時の型検査だけを維持します。910MDの時計・時間枠には影響しません。

現在の本体EQは±9dBです。受信側の±12dBは9000MJの表示軸へ収まる安全な範囲を定めたもので、本体の値を自動拡張・変換する指定ではありません。

2026-11-10から送信側は`sound_field`も送ります。許可するキーは`models/sound_presets.py`の`PRESETS`にある11個（`k_stadium`、`k_hall`、`k_live`、`k_theater`、`k_disco`、`k_club`、`k_jazz`、`k_studio`、`k_listening`、`k_church`、`k_bypass`）です。表示名、空文字、不明なキー、文字列以外は通知全体を拒否します。キー自体がない旧通知は受け入れ、音場が不明なためClub Discoを自動開始しません。910MDの`dsp_state`通知は変更していません。

## 送受信と表示

- 本体のバックエンドが状態変化時に送ります。同じJSONの重複は送信しません。試作画面からの応答は待ちません。
- 受信専用スレッドは最新の検証済み状態と世代番号を保ちます。世代が変わった時に表示スレッドが適用します。
- 最初の通知は現在値の同期です。次のEQ変更からEQ表示を開始し、1帯域だけ変わった場合はその帯域を選択します。
- DSP表示連動がONで、`dsp_enabled=true`かつ既知の`sound_field`へ変わると対応する11音場の図柄を開始します。最初から有効なら起動演出後に一度だけ表示します。別の音場は最後の選択へ置換し、DSP OFF・比較バイパスは中止します。同じ状態、`playback`だけの変更、音量やPCMで10秒の期限を更新しません。
- `k_bypass`の音場選択は、その専用図柄を表示します。実効DSPのOFF／原音比較とは区別し、`dsp_enabled`を表示のために書き換えません。受信済みの実効状態は写真内のDSPランプにも反映します。
- 「DSP表示確認」の選択はすべて表示側だけに保持します。親への返信や本体の音場変更はありません。旧Club Disco確認ボタンと、`sound_field`がない旧version 1通知も維持します。
- 本体DSP表示連動と本体EQ連動は独立しています。親から実際のEQが変わる場合は次のEQ操作を優先します。試作の確認ボタンから本体へ書き戻す通知はありません。
- 表示用EQを操作すると、本体の通知を記憶したまま表示確認用の値を使います。本体連動をONに戻すと最新の本体値へ戻します。
- PC音声の波形だけでは曲番号・Apple Musicの曲時間は取得できないため、`known=false`を使用します。SRCという表示用の選択をWindowsの出力先変更として扱いません。

## 不正値・切断

JSONの破損、未対応版、誤った型、NaN、無限大、範囲外、帯域数違いを受けた場合、そのメッセージ全体を破棄します。直前の有効値を維持し、ログへ記録します。

親のパイプがEOFになると終了要求を立て、表示ループから通常終了します。送信時のBrokenPipeは本体の音声処理を止めません。単独起動で親パイプを指定しない場合は、画面を閉じるまで動作します。

実装は`controllers/dpx9000_parent.py`、送信は`windows/reference_launcher.py`、更新の起点は`controllers/backend.py`です。全音場の表示状態は`controllers/dpx9000_display.py`が扱います。動作は`tests/test_dpx9000_effects.py`、`tests/test_dpx9000_club.py`、`tests/test_dpx9000_batch.py`で確認します。音響DSP係数やWindowsの出力経路は変更していません。
