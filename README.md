# mtg-captions

PC上のオンラインMTG音声をローカルでリアルタイム文字起こしし、同じWi-Fi上のスマホをリアルタイム字幕ディスプレイとして使うための個人開発ツール。

音声はすべてローカルの Whisper（whisper.cpp）で処理し、クラウドAPIには一切送信しない。画面ミラーリング・キャプチャも使わないため、macOS Live Captions の DRM系アンチキャプチャ制限や、MTGへの二重参加（不信感の原因）を回避できる。

## 全体構成

```
[会議アプリの出力音声]
    → macOS Multi-Output Device（AirPods + BlackHole 2ch）
        → AirPods（自分が聞く用）
        → BlackHole 2ch（仮想オーディオ）
            → whisper-stream（ローカルWhisper, リアルタイム文字起こし）
                → transcript.txt に逐次追記
                    → server.py（Pythonローカルサーバー, ポーリング配信）
                        → スマホのブラウザ（同一Wi-Fi, LAN経由）
```

## 前提条件

- Homebrew の `whisper-cpp`（`whisper-stream` コマンド）と `ffmpeg` がインストール済みであること
- Whisperモデルファイル（多言語対応、日本語文字起こしに `ggml-small.bin` を推奨）が `~/.cache/mtg-captions/models/ggml-small.bin` に配置済みであること
  ```bash
  mkdir -p ~/.cache/mtg-captions/models
  curl -L -o ~/.cache/mtg-captions/models/ggml-small.bin \
    https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin
  ```
- BlackHole 2ch（仮想オーディオドライバ）
  ```bash
  brew install --cask blackhole-2ch
  ```
  インストール後は **再起動が必要**（BlackHoleインストーラーの仕様）。

## 一回限りの手動セットアップ（Audio MIDI Setup）

この手順はGUI操作のみでスクリプト化できないため、手動で一度だけ行う。

1. 「Audio MIDI設定」アプリ（`/Applications/Utilities/Audio MIDI Setup.app`）を開く
2. 左下の「＋」→「複数出力装置を作成」
3. 作成した複数出力装置にチェックを入れる項目：
   - AirPods（自分の耳で聞く用）
   - BlackHole 2ch（文字起こし用のキャプチャ経路）
4. 「マスター装置」は AirPods 側にしておく（クロック同期のズレ防止）
5. macOS の「サウンド」設定 → 出力デバイスを、今作った複数出力装置に切り替える
6. 会議アプリ（Zoom/Google Meet等）のスピーカー出力先も同じ複数出力装置にする（会議アプリ側で個別に出力先を選べる場合）

以降、会議中の音声はAirPodsで聞きつつ、同時にBlackHole経由でも録音できる状態になる。

## 使い方

1. BlackHoleのデバイス番号を確認する（`run.sh` を番号なしで一度実行すると一覧が出る）
   ```bash
   ./run.sh
   ```
2. 表示された一覧から BlackHole 2ch のデバイス番号を確認し、指定して再実行
   ```bash
   MTG_CAPTIONS_DEVICE=<番号> ./run.sh
   ```
3. ターミナルに表示されるURL（`http://<MacのLAN IP>:8765`）をスマホのブラウザで開く（同じWi-Fiに接続していること）
4. 会議を開始すると、数秒遅れで字幕がスマホに表示される
5. 終了する場合はターミナルで `Ctrl+C`

## 環境変数（`run.sh`）

| 変数名 | デフォルト | 説明 |
|---|---|---|
| `MTG_CAPTIONS_DEVICE` | なし（必須） | whisper-streamのキャプチャデバイス番号（BlackHole 2ch） |
| `MTG_CAPTIONS_MODEL` | `~/.cache/mtg-captions/models/ggml-small.bin` | Whisperモデルファイルパス |
| `MTG_CAPTIONS_TRANSCRIPT` | `/tmp/mtg-captions-transcript.txt` | 文字起こしの出力先ファイル |
| `MTG_CAPTIONS_PORT` | `8765` | ローカルサーバーのポート番号 |
| `MTG_CAPTIONS_LANG` | `ja` | whisper-streamの言語コード |
| `MTG_CAPTIONS_OUTPUT_DEVICE` | なし（省略可） | 起動時に強制的に切り替えるmacOS出力デバイス名（後述のAirPods自動切替対策）。未指定なら何もしない |

## 既知の制約

- **サーバーは `0.0.0.0` で待ち受けるため、同一LAN上にいる第三者も認証なしで字幕（会議の発言内容）を閲覧できる**。自宅・信頼できるWi-Fi以外（オフィス共有LAN、カフェ等）では使わないこと
- BlackHoleのデバイス番号は環境や接続機器の増減で変わることがある。`run.sh` をデバイス番号なしで実行すると一覧が出るので、その都度確認する
- `whisper-stream` は起動時に一度だけ出力ファイルを開く（追記ではなく新規作成）。プロセスを再起動すると文字起こしファイルは空にリセットされる。スマホ側（`static/index.html`）は offset がファイルサイズを超えた場合に自動で表示をリセットして再同期する
- Wi-Fi環境が同一ネットワークでない場合（ゲストWi-Fi分離等）はスマホから接続できない
- モデルは `ggml-small.bin` を想定（精度と速度のバランス）。より高精度が必要なら `ggml-medium.bin` 等に差し替え可能（`MTG_CAPTIONS_MODEL` で指定）
- **スマホ画面が自動ロックでスリープする**: ページ側でScreen Wake Lock APIを試みるが、このAPIはセキュアコンテキスト（HTTPS/localhost）専用の仕様のため、本ツールの平文HTTP配信（`http://<LAN IP>:8765`）では動作しない可能性が高い（未検証）。確実に防ぐには、会議前にスマホ側で「自動ロックをオフ」にするか、iOSの場合は「アクセスガイド」機能を使う
- **AirPodsを接続すると出力デバイスが自動で切り替わり、文字起こしが止まる**（2026-07-08 実機確認）: macOSはAirPods接続時に出力先を単体のAirPodsへ自動で切り替える挙動があり、Multi-Output Device経由のBlackHoleキャプチャが無音になる（結果として`(音楽)`等のハルシネーションが出力される。whisper.cppは無音・非発話区間を学習データ由来のパターンで埋めようとする性質があり、これがハルシネーションの原因）。対策として [switchaudio-osx](https://github.com/deweller/switchaudio-osx)（`brew install switchaudio-osx`）を導入し、`MTG_CAPTIONS_OUTPUT_DEVICE=<Multi-Output Deviceの名前>`を指定して`run.sh`を起動すると、起動時に強制的に出力先を戻す。ただし**会議中にAirPodsが再接続（スリープ復帰等）した場合は再度切り替わってしまう**ため、その場合は手動で`SwitchAudioSource -t output -s "<デバイス名>"`を再実行するか、Sound設定から出力先を選び直す必要がある（未解決の既知の制約）
- **無音時に`(音楽)``[BLANK_AUDIO]`等の非発話注釈がハルシネーションされる**（2026-07-08対応、同日中に修正版へ更新）: `server.py`が半角/全角括弧・角括弧で囲まれた短い注釈を自動的に除去してから配信する。初期実装は固定24文字のholdback（末尾を一定文字数だけ次ポーリングへ持ち越す方式）でパターン分割を防ごうとしたが、この固定長カットが注釈の途中で切れることがあり、開き括弧側・閉じ括弧側が別々のポーリングで正規表現にマッチせずどちらも除去されずに漏れる（＝ターミナル側は消えているのにスマホ側にだけ残る）不具合があった。改行境界（`whisper-stream`の`-f`出力は1ステップごとに必ず改行される）でバッファする方式に置き換え、`terminal_filter.py`と同じ「常に完全な1ステップ分のテキストだけをフィルタする」設計に統一して解消した。ただし無音入力自体（音声ルーティングの問題等）の根本原因は解消されないため、字幕が長時間止まる場合は上記のAirPods自動切替等を疑うこと
- **ターミナルの生ログにも`(音楽)`等のフィルタが適用される（2026-07-08対応）**: `whisper-stream`本体（`examples/stream/stream.cpp`）は非VADモードだと1発話ごとの改行が保証されず、`\33[2K\r`で行を上書きしながら`printf`するため、`grep -v`のような行区切りベースのフィルタはターミナル側には適用できない（ソース確認済み）。そこで`terminal_filter.py`が`\33[2K\r`・改行のいずれかをステップ境界とみなしてバッファリングし、`server.py`と同じブラケット除去正規表現を適用してから実際のstdoutに書き出す方式で対応した。`run.sh`は`whisper-stream`の標準出力をプロセス置換で`terminal_filter.py`に通している。なお`stream.cpp`が起動時に一度だけ出す`[Start speaking]`という案内文言もブラケット形式のため誤って除去されないよう明示的に除外している

## License

MIT License. See [LICENSE](LICENSE) for details.
