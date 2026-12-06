# DPX-7000MD 調査と実装

対象をDPX-7000MDへ変更。2026-10-06調査。

## 確認した資料

- [ケンウッド公式取扱説明書 B64-1463-00](https://manuals.jvckenwood.com/download/files/B64-1463-00.pdf): 32-35ページでEQ選択、3件のメモリー、表示の選択方法を確認。59ページで9帯域・±12 dBを確認。保存先は `docs/dpx7000/manual.pdf`。
- [ケンウッドの1999年新製品発表](https://www.kenwood.com/jp/newsrelease/1999/press990517.html): DPX-7000MDのクロスライトディスプレイを確認。
- [実機動画: Edenilson / Dpx 7000 MD cd bluethoo](https://www.youtube.com/watch?v=n12pIUSh_QA): 動画プレーヤー内で1:09-1:44の各表示を確認。動画自体はダウンロードしていない。
- [実機動画: ヤンゾー / KENWOOD DPX-7000MD](https://www.youtube.com/watch?v=bDusru-ohBg): AUX再生時の奥行きのある格子と青・白の重なりを確認。

## 表示

公式の共通選択は Peak Hold / Trump / Aurora / Falling Star / Missile / Bird Wing / Wave / Heart Attack / Source。青と白はそれぞれ1-8、SCAN、OFFから独立選択できる。画面のSPEANAパネルに両方の操作を用意した。

映像に合わせ、中央の旧6100MD模様を廃止し、後方が狭く手前が広い格子、ペアになった表示列、左右のSFC・座席状の表示を描画する。9組・12段の格子を採用。入力は60/120/250/500/1k/2k/4k/8k/16k Hzを中心とした9帯域の左右音声で、隣接した2列へ割り当てる。このチャンネル割り当てと段数は映像に基づく実装上の解釈で、メーカーが公開した内部設計ではない。

| 表示 | 映像の位置 | 実装した動き |
| --- | --- | --- |
| Peak Hold | 1:09 | 白の音量柱と青の保持ピーク |
| Trump | 1:14 | 後方・上端から降りる白い面 |
| Aurora | 1:19 | 音の履歴に応じた帯と面 |
| Falling Star | 1:24 | 立ち上がりで発生して手前へ落下する光点 |
| Missile | 1:27-1:29 | 立ち上がりで発生して奥へ上昇する短い光跡 |
| Bird Wing | 1:34 | 音量に応じて伸縮する翼状の面 |
| Wave | 1:39 | 音量の履歴が横方向へ伝わる帯 |
| Heart Attack | 1:44 | 音量に応じて上下する左右の面 |
| Source | 説明書に名称あり | 現在のPC/FILEソースを円形表示。形状は本アプリの補完 |

更新周期、ピーク保持時間、各色の番号と内部アルゴリズムは公開されていない。保持0.35秒、落下0.65段比/秒、履歴50ms、巡回4秒は本アプリの近似値。名前と選択構成は説明書準拠、動作は観察に基づく近似であり、実機内部処理の完全再現ではない。無音・取得停止後は柱と履歴が消える。疑似音声で動かさない。

## EQ

DPX-7000MD用9バンド・±12 dBを追加。Rock / Pops / Dance / Vocal / Flatを直接押して選択でき、任意調整とM1-M3の保存・呼び出しも利用できる。旧DPX-770MD、Pioneer 13バンドは保持した。

実機の各プリセットの数値曲線と1操作あたりのdBは説明書に記載されていない。本アプリでは1 dB刻み、ジャンル別曲線は従来LABの近似。実測した実機カーブではない。移行時は9バンドの既存設定が整数dBの場合だけ新モデルに移し、1.5 dB値の設定は旧モデルで保持する。

低音増幅後に全体RMSを原音へ揃える処理が、高域まで一緒に減衰させていた。ファイル試聴、永続Windows挿入、旧互換グラフでこの自動音量補正を無効化。ピークリミッターは維持する。過大入力時はピーク保護が働くため、すべての入力で増幅後の音量を維持する設計ではない。

## Apple Music

[MicrosoftのGlobalSystemMediaTransportControlsSessionManager](https://learn.microsoft.com/en-us/uwp/api/windows.media.control.globalsystemmediatransportcontrolssessionmanager?view=winrt-26100)と[TimelineProperties](https://learn.microsoft.com/en-us/uwp/api/windows.media.control.globalsystemmediatransportcontrolssessiontimelineproperties?view=winrt-26100)を使用。Windows 10 1809以降のAPIを本プロジェクトで実装したC++ブリッジから読み取り、Pythonの別スレッド経由でUIへ渡す。Appleのログイン情報やWeb APIは不要。

このPCのApple Musicアプリで、曲名・日本語アーティスト・再生位置・曲長を取得できた。停止中の時計は保持。再生中はプレーヤーの更新時刻と再生速度から補間する。アプリが再生位置を公開しない場合は「--:--」、セッションがない場合は「PC AUDIO」。Apple Musicで一度再生してWindowsへメディアセッションを登録する必要がある場合がある。ブラウザー版や、別端末からBluetoothで送られる曲情報は今回の取得対象ではない。

## 検証結果

`reports/dpx7000/`と`logs/dpx7000_*.log`に保存。低音60 Hz +12 dBに対し、8 kHzの絶対レベル変化はプレビュー・永続挿入とも約+0.0004 dB。過大入力の出力ピークは0.94以下。Apple Music停止中の3回の取得で再生位置の変動は0。

復元用ZIPは `backups/before_dpx7000_20261006.zip`。元のcar_spectrumフォルダーは変更していない。
