# DPX-910MD 本体状態連携仕様

`dsp_state` は `enabled` とともに、任意の整数 `spectrum_response`（1〜5）を受け取ります。旧送信元の省略値は4です。親で追従速度を変更したときも新しい状態を送り、再生中のスペアナに反映します。

2026-11-06。内部通信の仕様。本体と試作が同じPC内で使う。外部サービスやネットワーク接続は追加しない。

## 目的と経路

本体のDSP設定を、独立して開くDPX-910MD試作のランプへ反映する。本体のPythonバックエンドが、既存の子プロセス標準入力パイプへUTF-8のJSONを1行ずつ送る。

DSP状態は `selection.dsp_enabled and not reference`。EQだけを有効にしても点灯させない。比較用バイパス中は消灯し、音源の停止そのものは設定を変更しない。

## メッセージ version 1

```json
{"event":"dsp_state","version":1,"enabled":true}
```

| 項目 | 型 | 意味 |
| --- | --- | --- |
| event | 文字列 | `dsp_state` 固定 |
| version | 整数 | `1` |
| enabled | 真偽値 | ONならtrue、OFFならfalse。文字列・数値は受け付けない |

行末は改行。起動直後と状態変更時だけ送る。同じ状態の繰り返し送信は省く。試作は最後の有効な状態だけを持ち、メッセージを無制限にためない。

## エラーと終了

- 未受信・単独起動ではOFF。
- 不正JSON、未知のevent/version、enabledの型違いは無視する。既存の正常な状態は保持する。
- 読み込み用スレッドではPygameや音声を操作しない。表示用スレッドが最新状態を取得する。
- パイプがEOFになったらOFF扱いにし、従来どおり試作を正常終了する。
- 試作を先に閉じても、送信側は閉じたパイプのエラーを処理し、本体の音声や操作を継続する。

送信は `windows/reference_launcher.py`、本体側の呼出しは `controllers/backend.py`。受信は `controllers/dpx910_parent.py`、表示状態は `models/dpx910.py`、ランプの反映は `controllers/dpx910_controller.py`。
