1. 要件の要約
- Issue #2252（Oracle で SERIALIZABLE 分離レベルを使うジョブリポジトリ向けの `INITRANS` 要件のドキュメント化）を、ガイドラインのペルソナ（Spring Batch 業務歴2〜3年の中堅エンジニア）向けに日本語で要約する。
- 構成は 課題概要／原因／対応方針 とする。本件は type: enhancement かつ documentation の課題で、bug ではない。そのため「バグの発生タイミング」は書かない。

2. 前提と未確認点
- 入力は translated.md、input_diff.txt（PR #5610）、input_meta.json。
- ファイルは作らず、要約本文は writer が別途書く。出力形式は、この実行契約に従う。
- ガイドライン内の出力ディレクトリ、ファイル名、temperature などの指定は適用しない。
- 冒頭の AI 明示は、実行契約の扱いに従う。translated.md に付いている「GitHub Copilot / Claude Sonnet 5.5、2026年12月27日」の表記を流用してよいかは未確認。
- `#` 参照のリンク化は実行契約の扱いに従う。リンク先は次の通り。
  - Issue: https://github.com/spring-projects/spring-batch/issues/2252
  - PR: https://github.com/spring-projects/spring-batch/pull/5610
- 未確認点
  - 影響バージョンは 2.0.1（Jira 時代の BATCH-1328）で、現行 6.x で同じ現象が起きるかは入力に記載がない。
  - Oracle の「INITRANS 3 以上が必要」という根拠は、元投稿（フォーラムのリンク）と diff の注記にしかない。入力から検証できる範囲に限る。
  - 元の例外メッセージ（ORA-xxxxx 等）は入力にない。補足しない。
  - PR のマージコミットのハッシュは入力にない。リンクは PR #5610 のみ。
  - コメント 5（esoni）が求めた推奨スクリプトのリンクに対し、diff では Oracle 公式ドキュメントへのリンクが追加された。ただし、これが質問への回答として意図されたかは不明。
  - Dave Syer の「BATCH_JOB_EXECUTION のみに設定する」案と、Ian Brandt の「BATCH_JOB_INSTANCE にも必要」という指摘は、結論が出ていない。

3. 影響範囲
- 要約対象は translated.md の本文とコメント 1〜5。
- diff の変更ファイルは `spring-batch-docs/modules/ROOT/pages/schema-appendix.adoc` の1つだけ。
  - メタデータテーブルのインデックス推奨表の直後に `[NOTE]` ブロックを追加している。
  - コードやサンプル DDL（`schema-oracle*.sql`）は変更していない。
- 読者への影響は、Oracle と `SERIALIZABLE` の組み合わせでバッチを運用する人が、DDL に `INITRANS` を自分で設定すべきかを判断する材料になること。実行時の挙動は変わらない。

4. 実装手順（writer が要約を書く手順）
1. translated.md と input_diff.txt を再読し、事実を整理する。本文、コメント 1〜5、diff の内容を対応付ける。
2. 冒頭に AI 明示を置く。形式は実行契約に従う。
3. 「課題概要」を書く。
   - 内容は、`SimpleJobRepository`（`AbstractJobRepositoryFactoryBean` 由来）の既定分離レベルが `SERIALIZABLE` であること、Oracle では `INITRANS` が 3 以上必要とされること、サンプル DDL に設定がないこと。
   - 補足が要る用語は 1〜2 文で説明する。対象は `INITRANS`（ブロック内のトランザクション用エントリ領域の予約数）と `SERIALIZABLE`。
   - ジョブを連続実行すると、`SyncTaskExecutor` でも例外が起きうる点を、業務への影響として書く。
   - 表を使う。たとえば、議論に出たテーブル（BATCH_JOB_EXECUTION、BATCH_JOB_INSTANCE、BATCH_JOB_PARAMS、BATCH_JOB_EXECUTION_CONTEXT）と、その論点を整理する。
   - PlantUML は、状態やシーケンスの説明が入力から支えられる場合だけ使う。たとえば、同一ブロックへの複数トランザクションと INITRANS 不足の関係を図にする。入力にない内部動作の推測は避ける。支えられない場合は、表のみとして図は省略する。使う場合は md に埋め込む。
4. 「原因」を書く。サンプル DDL は出発点であり、インデックスなどの DBA 向け最適化をあえて含めていない（Dave Syer、Mahmoud Ben Hassine のコメント）。そのため、`INITRANS` も未設定のままだった。この点が原因である。
5. 「対応方針」を書く。
   - 根拠は、issue のやり取りと diff（PR #5610）の両方。
   - issue の結論は「ドキュメントの改善としてタグ付けする」というもの。
   - diff の内容は、schema-appendix.adoc に NOTE を追加し、Oracle の `SERIALIZABLE` では DBA と相談して `INITRANS`（3 以上、競合が多ければそれ以上）を確認するよう案内するもの。サンプル DDL は変更しない。
   - Oracle 公式ドキュメントへのリンクを、元のリンクのまま維持する。
6. issue 本文と diff の齟齬を確認し、結果を明記する。確認点は次の通り。
   - issue 本文はサンプル DDL への `INITRANS` 設定を提案していたが、実際の対応はドキュメント注記のみ。
   - 対象テーブルは issue では議論中（EXECUTION／INSTANCE）。diff は「メタデータテーブル」と総称し、特定していない。
   - diff の注記は、コメント 5 が求めた推奨スクリプトを示していない。
   - 齟齬がなければ、整合している旨を書く。
7. 「バグの発生タイミング」は、bug でないため省略する。省略の理由は、writer が確認するための注記として扱う。
8. 注意点を適用する。
   - クラス名、メソッド名、設定値（`SimpleJobRepository`、`INITRANS` など）をバッククォートで囲む。
   - `#` 参照は、実行契約の扱いに従ってリンク化する。
   - 入力にあるリンク（Meta-Data Schema、Oracle ドキュメント、Jira）は維持する。
   - 推測は書かない。

5. 検証方法
- 要約の各記述を、translated.md か input_diff.txt の該当箇所に突き合わせる。入力にない情報（ORA エラー番号、コミットハッシュ、現行バージョンでの再現など）が混ざっていないかを見る。
- 構成が 課題概要／原因／対応方針 になっていて、bug でないのでバグ発生タイミングの節がないことを確認する。
- diff が変更しているのは adoc のみで、DDL は変更していないという記述が正しいことを確認する。
- issue と diff の齟齬の有無が明記されていることを確認する。
- 用語補足、表、PlantUML（使う場合）が妥当で、構文が崩れていないことを確認する。
- クラス名、メソッド名のバッククォート、リンクの維持、`#` 参照のリンク化、AI 明示の形式が実行契約通りであることを確認する。
- 文体が、中堅エンジニア向けで、業務への影響が分かるものになっていることを確認する。
