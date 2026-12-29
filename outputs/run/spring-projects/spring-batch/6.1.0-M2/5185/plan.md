## 1. 要件の要約

- [#5185](https://github.com/spring-projects/spring-batch/issues/5185)（非同期処理APIを`spring-batch-core`へ移動、6.1.0-M2）の修正を、`translated.md`と`input_diff.txt`をもとに日本語で要約する。
- 読者は Spring Batch 歴2〜3年の中堅エンジニア。移行作業（依存関係、import、XML の`class`属性）への影響が具体的に伝わる記事にする。
- 構成は「課題概要／原因／対応方針」とする。ラベルが`type: enhancement`と`api: deprecation`で、内容も配置の見直しのため、「バグの発生タイミング」は設けない。

## 2. 前提と未確認点

**前提**
- 移動対象は`AsyncItemProcessor`、`AsyncItemWriter`、`ChunkTaskExecutorItemWriter`の3クラス。
- 移動先はいずれも`org.springframework.batch.core.step.item`パッケージ。

**未確認点**
- **diff の欠落**: `input_diff.txt`は50,000文字で切り詰められている。旧`ChunkTaskExecutorItemWriter`の削除部分の途中で終わり、以降の変更（integration側のテスト、サンプル、他のドキュメントなど）は確認できない。
- **バージョンの不一致**: マイルストーンは6.1.0-M2だが、非推奨の表記は`since 6.0.4`。6.0.4への取り込みを求めるコメント6には返信がなく、実際に6.0.4に入ったかは入力から判断できない。
- **PR の状態**: diff は PR [#5409](https://github.com/spring-projects/spring-batch/pull/5409) のもの。マージの有無や、マージ時の追加修正は入力に記載がない。
- **旧クラスの削除時期**: `@Deprecated`に`forRemoval`の指定がなく、削除予定は不明。
- **旧ハンドラーの実装**: `ChunkProcessorChunkRequestHandler`の中身は diff にない。新実装の例外処理が旧動作と同等かは断定できない。
- **AI明示と`#`参照リンク化**: 実行契約が優先とあるが、具体的な扱いは書かれていない。writer への指示に従い、指示がなければ確認が必要。

## 3. 影響範囲

**記事作成で扱うファイル**
- 入力: `translated.md`、`input_diff.txt`
- 出力: writer の実行契約で指定されたファイルのみ

**記事で説明する変更（diff で確認できる範囲）**

| 区分 | 対象 | 変更内容 |
|---|---|---|
| core 本体 | `AsyncItemProcessor`、`AsyncItemWriter`、`ChunkTaskExecutorItemWriter` | 新規追加（実装の本体） |
| core テスト | 上記3クラスの`〜Tests` | 新規追加 |
| integration 本体 | `integration.async`の2クラス、`integration.chunk`の1クラス | core 側を継承する非推奨クラスに変更 |
| ドキュメント | `asynchronous-processing.adoc` | XML 設定例2か所の`class`属性を新パッケージに変更 |

## 4. 実装手順

1. **入力の読み込み**: 2ファイルを通読し、issue 由来の事実と diff 由来の事実を分けて整理する。

2. **課題概要**
   - 発端は、Local Chunking がなぜ`spring-batch-integration`にあるのかという質問だったことを述べる。
   - 実害は、Spring Integration が不要な利用者も`spring-batch-integration`と推移的依存を抱えること。
   - 次の用語に1〜2文の補足を入れる。
     - Local Chunking（Remote Chunking との違いを含む）
     - `AsyncItemProcessor`と`AsyncItemWriter`の組み合わせ（`Future`の受け渡し）
     - 推移的依存
   - 表で、`processChunkConcurrently`（アイテム単位、core）、Local Chunking（チャンク単位、移動前は integration）、Remote Chunking（外部ワーカー、integration）を比較する。

3. **原因**
   - 不具合ではなく、v6での設計判断によるものと明記する。
   - メンテナーが非同期処理APIを1つのモジュールにまとめるため選択肢2（integration に残す）を採用し、後に「選択肢1を採用すべきだった」と述べた経緯を書く。

4. **対応方針**
   - 3クラスの新旧の完全修飾名を対応表にする。
   - 旧クラスは core 側を継承する形で残るため、既存コードは当面使えるが非推奨になることを説明する。
   - 読者の作業を整理する。
     - import と XML の`class`属性を変更する。
     - 他の integration 機能を使っていなければ、`spring-batch-integration`への依存を外せるか検討する。
   - `ChunkTaskExecutorItemWriter`の内部変更を説明する。
     - `ChunkRequest`／`ChunkResponse`とハンドラーを経由せず、`ChunkProcessor`を直接呼ぶ。
     - `beforeStep`で、前回の`responses`などを初期化する。

5. **図（PlantUML）**: Markdown に埋め込み、次の2点に絞る。
   - クラス図: 新旧クラスの継承関係とモジュールの配置。移動の全体像を示すため優先する。
   - シーケンス図: `ChunkTaskExecutorItemWriter`の`write`でワーカーに処理を渡し、`afterStep`で結果を待って集計する流れ。
   - 状態遷移の変更はないため、状態遷移図は使わない。

6. **issue と diff の齟齬の明記**
   - コメント2は「機能への影響はなく import が変わるだけ」とするが、diff では`ChunkTaskExecutorItemWriter`の内部実装が変わり、`beforeStep`に初期化が追加されている。
   - issue の「移動」は、diff では旧クラスを非推奨として残す段階的な移行になっている。
   - マイルストーン6.1.0-M2と`since 6.0.4`が一致しない。
   - diff が途中で切れており、確認範囲が限られることも添える。

7. **仕上げ**: クラス名とメソッド名をバッククォートで囲み、入力にあるリンクを維持する。

## 5. 検証方法

- **構成**: 3つの見出しがそろい、「バグの発生タイミング」がないこと。
- **事実**: パッケージ名、クラス名、`since`の値を`input_diff.txt`と照合する。経緯と発言者は`translated.md`と照合する。
- **推測の排除**: 6.0.4への収録、PR のマージ、旧クラスの削除時期を断定していないこと。
- **齟齬**: 手順6の各項目が記載されていること。
- **読者適合**: 用語の補足が1〜2文に収まり、移行時の作業が具体的に分かること。
- **表記**: PlantUML の`@startuml`と`@enduml`が対応し、表とリンクが崩れていないこと。可能なら図を描画して確認する。
- **実行契約**: 出力ファイル名、AI明示、`#`参照の扱いが writer への指示どおりで、指定外のファイルを作っていないこと。
