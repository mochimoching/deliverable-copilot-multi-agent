## 1. 要件の要約

- issue #5439(`SimpleJobOperator.restart(JobExecution)` が実際の失敗理由を「job execution already running」で隠すバグ)と PR #5440 の差分を統合し、日本語の要約記事を作る。
- 想定読者は Spring Batch 歴 2〜3 年の中堅エンジニア。構成は「課題概要／原因／対応方針／バグの発生タイミング」とする。`type: bug` ラベルがあるため、発生タイミングの節は必須。
- 再起動失敗時のログ調査や例外処理、アップグレードへの影響が具体的に伝わる内容にする。

## 2. 前提と未確認点

**前提**
- 根拠は `translated.md` と `input_diff.txt` のみとする。一般的な Spring Batch の知識は用語補足に限り、この issue 固有の事実としては書かない。

**未確認点(記事で断定しない)**
- **発生バージョン**: 明記がない。`for: backport-to-6.0.x` ラベルから 6.0.x 系への影響はうかがえるが、混入したバージョンは特定できない。6.1.0-M2 は修正側のマイルストーンであり、発生バージョンではない。
- **発生コミット**: 入力に情報がなく、リンクを付けられない。
- **PR #5440 の状態**: マージの有無、マージコミット、6.0.x へのバックポート完了と収録バージョンは不明。
- **`ILLEGAL_STATE_MSG` の全文**: diff に定義がなく、最終的なメッセージの完全な文字列は再現できない。
- **`run(...)` の `throws` 宣言**: diff に含まれない。`JobRestartException` がそのまま伝播することは、catch 対象から外れたことと issue の記述から説明する。
- **上記以外の例外**: `catch (Exception e)` の廃止により、想定外の実行時例外は `JobRestartException` にラップされなくなると diff から読める。ただし issue に言及はなく、実際に起こり得る例外の種類も不明。
- **実行契約の細部**: 「AI明示と#参照リンク化の扱い」の具体的な指示が、受け取った契約文にない。writer 側に指示があればそれに従い、なければガイドラインの書式を使う。モデル名は writer の実際のモデル名とする。

## 3. 影響範囲

**記事作成で参照するファイル**
- `translated.md`: 課題、影響、期待動作、修正案、コメント 1
- `input_diff.txt`: 実際の修正とテスト
- 要約の出力先は、writer に渡される実行契約の指定に従う。

**記事で扱う Spring Batch 側のファイル**
- `spring-batch-core/src/main/java/org/springframework/batch/core/launch/support/SimpleJobOperator.java`: `restart(JobExecution)` の例外処理
- `spring-batch-core/src/test/java/org/springframework/batch/core/launch/support/TaskExecutorJobOperatorTests.java`: `testRestartFromUnknownStatusSurfacesRealReason` の追加
- `TaskExecutorJobLauncher`: 具体的な例外のスロー元として説明するのみで、変更対象ではない。

**利用者への影響として書く観点**
- ログや監視で「job execution already running」の文言を条件にしている場合、修正後は一致しなくなるケースがある。
- `getCause()` で本来の理由を取り出している場合、`UNKNOWN` のケースでは例外の階層が変わる。

## 4. 実装手順

1. **冒頭**: AI 生成の明示を先頭に置き、続けてタイトル、issue #5439 と PR #5440 へのリンクを記載する。

2. **課題概要**
   - 最初に結論を 1〜2 文で述べる。再起動できない理由が何であっても「実行中」と表示され、調査を誤らせる問題である。
   - `UNKNOWN` のケースを具体例にし、本来のメッセージが cause に格下げされることを説明する。
   - 次の用語に 1〜2 文の補足を入れる。
     - `BatchStatus.UNKNOWN`(手動介入が必要になり得る状態)
     - `JobOperator` と `JobLauncher` 系の役割の違い
     - 例外の cause
   - 業務への影響として、存在しない実行中ジョブを探してしまい、必要な手動介入が遅れ得ることを書く。
   - PlantUML のシーケンス図を 1 つ埋め込む。登場要素は利用者、`SimpleJobOperator`、`TaskExecutorJobLauncher` とし、修正前に `UNKNOWN` の理由が置き換わる流れを示す。
   - 状態遷移図は使わない。問題の本質は状態遷移ではなく、例外の変換にあるため。

3. **原因**
   - 広範な `catch (Exception e)` が、固定文言の `JobRestartException` ですべてをラップしていたことを記載する。
   - ランチャー側は正しい例外をスローしており、問題はオペレーター側にあることを明確にする。

4. **対応方針**
   - 修正前後の比較表を作る。列は「失敗理由／例外」「修正前の最上位メッセージ」「修正後の最上位メッセージ」「修正後の cause」とする。

   | 行 | 修正後の扱い |
   |---|---|
   | `JobExecutionAlreadyRunningException` | 従来どおり「already running」としてラップ |
   | `JobRestartException`(`UNKNOWN` など) | catch されず、そのまま伝播 |
   | `JobInstanceAlreadyCompleteException` | 元のメッセージを引き継いでラップし、cause に元の例外を保持 |
   | `InvalidJobParametersException` | 同上 |

   - 追加テストの内容を説明する。完了した実行を `UNKNOWN` に更新して再起動し、メッセージに「Cannot restart job from UNKNOWN status」が含まれることを確認している。
   - 利用者が確認すべき点として、第 3 節の文言依存と `getCause()` 依存を挙げる。

5. **issue 本文と diff の齟齬を確認して記載**
   - 修正方針は実質的に一致している、と明記する。
   - issue の「変更せずに再スロー」は、明示的な再スローではなく、catch しないことで実現されている。結果は同じである。
   - コメント 1 は cause の保持もアサートする案だが、追加テストが検証するのはメッセージのみである。また `UNKNOWN` のケースでは元の例外がそのまま届くため、ラップによる cause は付かない。
   - 完了済み、パラメータ不正、実行中の各ケースのテストは、この diff には含まれない。
   - これらは不具合とは評価せず、差異として書く。

6. **バグの発生タイミング**
   - 発生バージョンは「入力情報からは特定できない」とし、バックポートラベルの事実を添える。
   - 発生コミットは「入力情報に記載なし」とし、リンクを作らない。
   - 修正側の情報(マイルストーン 6.1.0-M2、PR #5440)は、発生情報と区別して書く。

7. **仕上げ**: クラス名とメソッド名をバッククォートで囲み、issue/PR 番号のリンクと文体を整える。

## 5. 検証方法

- **構成**: AI 明示と必須 4 節が、ガイドラインの順にそろっているか確認する。
- **事実の照合**: 比較表の各行を `input_diff.txt` の catch 節と突き合わせる。特に `JobRestartException` を「新たにラップされる」と誤記していないか確認する。
- **齟齬の記載**: 手順 5 の 3 点(再スローの実現方法、cause の検証、テスト範囲)が反映されているか確認する。
- **推測の排除**: 発生バージョン、発生コミット、マージ状況、バックポート完了、`ILLEGAL_STATE_MSG` の全文を断定していないか確認する。
- **図**: PlantUML の開始・終了タグとコードブロックが閉じており、可能なら描画できること、内容が本文と一致することを確認する。
- **リンクと表記**: #5439 と #5440 の URL が入力と一致し、識別子がバッククォートで囲まれているか確認する。
- **読者適合**: 用語補足が 1〜2 文に収まり、ログ調査とアップグレード時の確認点が具体的に読み取れるか確認する。
