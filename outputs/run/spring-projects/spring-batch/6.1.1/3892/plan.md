1. 要件の要約
- issue #3892（Docker コンテナ内で `FlatFileItemWriterTests.testOpenWithNonWritableFile` が失敗し、ビルドが通らない）への修正を、ガイドラインの想定読者（Spring Batch 業務経験2〜3年の中堅エンジニア）向けに日本語で要約する。
- 構成は、AI 明示、課題概要、原因、対応方針、バグの発生タイミングとする。入力は translated.md と input_diff.txt（PR #5609 の diff）。

2. 前提と未確認点
- バグ判定: ラベルが `type: bug`、`in: build`。ただし実態は「テストが root 実行環境に依存して失敗する」問題で、製品コードの不具合ではない。この点は要約で明示する。
- バグが発生したバージョンは、issue 本文に `5.0.0-SNAPSHOT` のビルドログがある（作成日 2021-04-21）。一方、マイルストーンは 6.1.1。発生バージョンは「ログ上は 5.0.0-SNAPSHOT で確認」と書き、それ以上は断定しない。
- 発生コミットは入力のどこにも記載がない。推測せず「入力からは特定できない」と書く。リンクを付けられるのは、入力にある issue URL と PR URL（https://github.com/spring-projects/spring-batch/pull/5609）まで。
- PR #5609 のマージ有無やコミット SHA は diff ヘッダに無く、未確認。「PR #5609 を参照した diff」とだけ書く。
- 使用モデル名と生成日: モデルは Claude Sonnet 5.5（実行環境の情報）。日付は実行日の 2026年12月27日とする。AI 明示の書式は、ガイドライン本文の「*（…生成されました）*」形式で統一する。例では書式が揺れているため、書式は writer が一つに決める。
- 出力先: ガイドラインのディレクトリ指定は無視する。実行契約に従い、指定されたファイル名と本文テキストで返す。
- コメント 1 の `UnixFileSystem_md.c` 等のリンクは入力にあるため、引用する場合はリンクを維持する。
- issue 本文は 5.0 時代、diff のパスは `org.springframework.batch.infrastructure...`（新しいパッケージ構成）で、時期がずれている。これは齟齬ではなく経緯の差として扱うが、writer は断定を避ける。

3. 影響範囲
- 要約対象の入力: translated.md、input_diff.txt、input_meta.json（参考のみ）。
- diff の変更対象: `spring-batch-infrastructure/src/test/java/org/springframework/batch/infrastructure/item/file/FlatFileItemWriterTests.java`
  - `testOpenWithNonWritableFile` のみを修正（著作権年の更新と Mockito の static import 追加を含む）。
  - 製品コード（`FlatFileItemWriter` 本体）への変更はない。
- 読者への影響: root で Maven ビルド（Docker や CI コンテナ）を実行する人。製品の実行時動作には影響しない。

4. 実装手順（writer が要約を書く手順）
1. 先頭に AI 明示を書く（Claude Sonnet 5.5、2026年12月27日）。
2. 課題概要を書く。
   - 「Docker 上の root 実行で `./mvnw package` がテスト失敗し、後続モジュールが SKIPPED になる」という内容にする。
   - 再現手順は `maven:3-openjdk-8` イメージ。
   - 失敗箇所は `FlatFileItemWriterTests.testOpenWithNonWritableFile`（`Should be readonly file` のアサーション）。
   - 補足が必要な用語は 1〜2 文で説明する。対象は、root は権限チェックを素通りすること、`File#canWrite`、`setReadOnly`、Maven のリアクターでの SKIPPED。
   - 表を使う。例は「通常ユーザー／root での `setReadOnly` 後の `canWrite` 結果」と「ビルド結果」の比較。
   - PlantUML のシーケンス図を使えるか判断する。例は「テスト → `setReadOnly` → `canWrite`（OS の `access` 呼び出し）→ root だと true → アサーション失敗」。issue 本文とコメント 1 に根拠があるため作成可。
3. 原因を書く。
   - コメント 1（dnl50）の説明をもとにする。`File#canWrite` は `access` C 関数に委譲され、Docker 内の root は 444 でも書き込み可と判定される。
   - コメント 2（snate）の再現・確認結果として、非 root ユーザーのイメージで成功した点を添える。
   - JDK 内部の実装リンクは維持する。
4. 対応方針を書く。
   - issue 側の整理: 回避策は非 root 実行。
   - diff 側の整理: 実ファイルの読み取り専用化をやめ、Mockito で `File`（`exists()`→true、`canWrite()`→false）と `WritableResource`（`getFile()`）をモックする。これで OS や実行ユーザーに依存しなくなる。
   - 統合: issue は「環境側で回避」、PR は「テスト側で環境依存を排除」。
   - 齟齬確認: issue 本文には修正案としてテスト変更が書かれていない。この差を「齟齬」または「補足」として明記する。diff が issue を解消すると断定できるかは、コメントに PR への言及がないので慎重に書く。
   - 表を使う。例は「修正前後の比較」（ファイル実体の操作、権限判定の依存先、root での結果）。
   - 修正は 1 テストのみで、製品コードは変更なしと明記する。
5. バグの発生タイミングを書く。
   - ラベルは `type: bug`。ただし実態はテスト環境依存である旨を添える。
   - バージョンは、issue のログから 5.0.0-SNAPSHOT で確認、と書く。
   - コミットは「入力から特定不可」と書く。
   - リンクは issue URL と PR #5609 のみ。
6. 注意点を反映する。
   - クラス名・メソッド名はバッククォートで囲む。
   - `#3892` と `#5609` は、すべてリンク形式にする。
   - 入力にあるリンクは維持する。
   - 推測は書かない。
7. 出力は本文テキストのみとする。ファイルは作らない。

5. 検証方法
- 構成の確認: AI 明示、課題概要、原因、対応方針、バグの発生タイミングの順で、見出しが揃っていること。
- 事実の突合: 次の項目が translated.md と input_diff.txt の内容と一致していること。
  - クラス名・テスト名
  - Docker イメージ名
  - バージョン（5.0.0-SNAPSHOT、マイルストーン 6.1.1）
  - PR 番号
  - diff の変更内容（モック化の対象）
- 推測の排除: コミット SHA やマージ状況を書いていないこと。
- 体裁の確認:
  - PlantUML は ```plantuml ブロックで、文法的に正しいこと。
  - 表が崩れていないこと。
  - バッククォート囲みと、`#` 参照のリンク化が漏れていないこと。
- 齟齬確認の記述: issue と diff の差が明記されていること。
- 読者適合: 基本概念の説明が過剰でなく、読者が知らなそうな概念（root と権限判定、`access` 関数）には補足があること。
