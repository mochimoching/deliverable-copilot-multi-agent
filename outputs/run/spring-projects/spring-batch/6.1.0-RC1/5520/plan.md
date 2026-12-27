１. 要件の要約
- issue #5520（`FlatFileItemReaderBuilder` で `comments(...)` の後に `addComment(...)` を呼ぶと `UnsupportedOperationException` になるバグ）と、対応する PR #5523 の diff を、ガイドラインのペルソナ（Spring Batch 業務歴 2〜3 年の中堅エンジニア）向けに日本語で要約する。
- 構成は「課題概要／原因／対応方針／バグの発生タイミング」。出力は writer が作る要約記事 1 本。

２. 前提と未確認点
- 入力は translated.md と input_diff.txt。input_issue.md は、translated.md があるため読まない。
- AI 明示は実行契約に従う。冒頭に `*（このドキュメントは生成AI(model_name)によって2026年12月27日に生成されました）*` の形式で書く。model_name は writer 自身のモデル名にする。
- issue 番号 #5520 と PR #5523 は、リンク形式 `[#5520](https://github.com/spring-projects/spring-batch/issues/5520)` などにする。PR の URL は diff に記載がある。
- 未確認点（入力に記載がないため、推測で書かず「記載なし」とする）：
  - バグが混入したコミット。issue には `cb69762` 時点の `main`（6.0.x）で確認とあるが、これは確認時点のコミットであり、混入コミットとは限らない。
  - バグが発生した正確なバージョン。issue は「6.0.x（main）と 5.x に存在」としているが、5.x のどのバージョンからかは不明。
  - 修正コミットの SHA。diff には PR #5523 の参照のみある。
  - ラベル `for: backport-to-6.0.x` は付いているが、実際にバックポートされたかどうかは不明。
- `addComment` の実装本体は diff に含まれない。コンテキスト行には「Add a string to the list of Strings...」の javadoc と `@see FlatFileItemReader#setComments(String[])` がある。issue 本文には「フィールドのデフォルト値は変更可能なリストで初期化されている」とあるが、diff には出てこない。そのため「`addComment` が `List.add` を呼ぶ」という説明は、issue 記述に基づくものとして扱う。

３. 影響範囲
- 修正対象（diff）：
  - `spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/file/builder/FlatFileItemReaderBuilder.java`（`comments(String...)` の 1 行）
  - `spring-batch-infrastructure/src/test/java/org/springframework/batch/infrastructure/item/file/builder/FlatFileItemReaderBuilderTests.java`（`testAddCommentAfterComments` の追加と著作権年の更新）
- 要約の入力：`translated.md`、`input_diff.txt`
- 読者への影響：Builder で `comments(...)` と `addComment(...)` を併用しているバッチ設定。5.x から 6.x へのアップグレードや、バックポート先 6.0.x の利用者。

４. 実装手順（writer が要約を書く手順）
1. 冒頭に AI 明示を置く（上記書式）。
2. `translated.md` を読み、issue 本文を整理する。ラベル `type: bug`、マイルストーン 6.1.0-RC1、状態 closed を確認する。
3. `input_diff.txt` を読み、変更内容を把握する。
   - 本体は `comments` の代入を `new ArrayList<>(Arrays.asList(comments))` に変更した 1 行のみ。
   - テストは `comments("@")` の後に `addComment("+")` を呼び、`@` と `+` で始まる行がコメントとして読み飛ばされることを検証する。
4. 「課題概要」を書く。
   - 症状、再現コード（issue の再現手順に沿う）、業務への影響（設定の組み合わせ次第で実行時に例外になること）を書く。
   - 補足を 1〜2 文入れる概念：
     - `Arrays.asList` が返す固定サイズリスト。set はできるが add/remove はできない。
     - Builder パターン。
     - `FlatFileItemReader` のコメント行スキップ。
   - 表の使いどころ：呼び出し順ごとの動作比較（`addComment` のみ／`comments` のみ／`comments`→`addComment`）を、修正前後で比較する。ただし、入力から裏付けられる範囲に限る。
   - PlantUML は、呼び出し順を示すシーケンス図（利用者→Builder→List）を埋め込む。修正前は `add` で例外、修正後は成功、という対比にする。図は必須ではない。事実に基づく単純なものに留める。
5. 「原因」を書く。`comments(String...)` が `Arrays.asList` の固定サイズリストをそのまま保持し、後続の `addComment` の `List.add` が `UnsupportedOperationException` になる、という内容。`addComment` の実装は diff 外のため、issue の記述に基づくと明記する。
6. 「対応方針」を書く。
   - issue の内容と diff の内容を統合する：変更可能な `ArrayList` でコピーして保持する方針と、追加したテストの内容。
   - issue と diff の齟齬を確認し、結果を明記する。
     - 確認観点：issue が求める「変更可能なリストを保持」と diff の `new ArrayList<>(...)` が一致するか。
     - 確認観点：issue は「修正とテストを含む PR を提出予定」としており、diff にテストがあって一致するか。
     - 確認観点：issue は「フィールドのデフォルト値の初期化方法と同様に」とするが、diff にフィールド宣言がなく検証できないこと。
     - 齟齬がなければ「齟齬なし」と書く。あれば内容を明記する。
   - PR #5523 へのリンクを維持する。
7. 「バグの発生タイミング」を書く（type: bug のため記載する）。
   - 確認バージョンは issue 記載の「6.0.x（main）、5.x にも存在」とする。
   - 確認時点のコミット `cb69762`。リンクは `https://github.com/spring-projects/spring-batch/commit/cb69762` とする。ただし混入コミットではないと明記する。
   - 混入コミットやバージョンの特定は「記載なし」とする。
8. 書式を整える。クラス名・メソッド名はバッククォートで囲み、issue/PR 番号はリンク化し、入力中のリンクは維持する。文体は「です・ます」調で、堅すぎないようにする。

５. 検証方法
- 構成確認：冒頭に AI 明示があり、「課題概要／原因／対応方針／バグの発生タイミング」が揃っている。
- 事実確認：記載した内容が `translated.md` と `input_diff.txt` に裏付けられている。バグ混入コミット、バージョン、バックポート状況などを推測で補っていない。
- 齟齬確認：issue と diff の突き合わせ結果が対応方針に明記されている。
- 書式確認：
  - クラス名・メソッド名がバッククォートで囲まれている。
  - #5520 と #5523 がリンク化されている。
  - PlantUML のコードブロック（`@startuml`〜`@enduml`）が閉じている。
  - 表の列数が揃っている。
- 内容確認：補足説明が 1〜2 文で、基本概念の説明が冗長でない。業務への影響が読み取れる。
