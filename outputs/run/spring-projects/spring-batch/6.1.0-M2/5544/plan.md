## 1. 要件の要約

- `translated.md`（issue #5544）と `input_diff.txt`（コミット db57cf5f3e8a）をもとに、Spring Batch 歴2〜3年の中堅エンジニア向けの日本語要約記事を作る。
- 主題は、リポジトリ/DAO層のカウントメソッドが「不明なジョブ/ステップ」を正しく判定できない問題である。修正では、例外を投げない `countJobInstances` / `countStepExecutions` を追加し、既存メソッドを非推奨化した。
- `type: bug` ラベルがあるため、「課題概要／原因／対応方針／バグの発生タイミング」の4節で構成する。

## 2. 前提と未確認点

**前提**
- 入力は `translated.md` と `input_diff.txt` のみとする。原文 `input_issue.md` は訳の確認にだけ使う。
- 翻訳にコメント欄はなく、issue 本文と関連課題だけが載っている。
- 修正対象のマイルストーンは 6.1.0-M2。非推奨化は 6.1、削除予定は 7.0。

**未確認点（記事で断定しない）**
- **バグの発生バージョンと混入コミット**：入力に記載がない。db57cf5f3e8a は修正コミットであり、混入コミットとして書かない。
- **関連 issue の中身**：#5124、#5252、#5257 は、本文で触れられた範囲しか分からない。
- **`StepExecutionDao` の現状**：diff に変更がない。`SimpleJobExplorer` が変更前から `stepExecutionDao.countStepExecutions` を呼んでいることだけが読み取れる。
- **`SimpleJobRepository` の扱い**：diff に現れないため、新メソッドをどう提供しているかは確認できない。
- **`JobOperator` 側の存在検証**：diff に変更がなく、現在の検証内容は確認できない。
- **AI明示と `#` 参照リンク化**：実行契約が優先とされているが、具体的な扱いは示されていない。writer への指示に従い、指示がなければ重複や自己判断による付与を避ける。

## 3. 影響範囲

**記事の作成で扱うファイル**
- 読み取り：`translated.md`、`input_diff.txt`
- 出力：writer への実行契約で指定されるもの（この計画では作成しない）

**記事で説明する変更対象**

| 分類 | ファイル | 変更の要点 |
|---|---|---|
| API | `JobRepository.java`、`JobExplorer.java` | 新メソッド2種を追加し、旧メソッド2種を非推奨化 |
| API | `JobInstanceDao.java` | `countJobInstances` を追加し、`getJobInstanceCount` を非推奨化 |
| 実装 | `JdbcJobInstanceDao.java`、`MongoJobInstanceDao.java` | 新メソッドは件数だけを返す。旧メソッドは名前を確認して例外を投げる動作を維持し、件数取得を新メソッドに委譲 |
| 実装 | `SimpleJobExplorer.java` | 新メソッドを追加。ステップ側の旧メソッドは新メソッドに委譲し、存在確認の TODO を削除 |
| 実装 | `ResourcelessJobRepository.java` | ジョブ件数は 1 か 0 を返す。ステップ側は、認識できないジョブインスタンスなら引き続き `IllegalStateException` |
| 呼び出し元 | `SimpleStepHandler.java`、`JobFlowExecutor.java` | 新メソッドへ移行し、try/catch を削除 |
| テスト | `AbstractJobRepositoryIntegrationTests.java`、`ResourcelessJobRepositoryTests.java`、`TaskletStepExceptionTests.java` | 新メソッドへの置き換えと、未知/既知の名前のケースを追加 |
| 文書 | `whatsnew.adoc` | 6.1 の非推奨一覧に追記 |

## 4. 実装手順（writer が要約を書く手順）

1. **入力を通読する。** issue の主張と diff の事実を分けてメモする。

2. **冒頭を書く。** タイトル、issue 番号、URL を置く。AI明示は実行契約の扱いに従う。

3. **「課題概要」を書く。**
   - 最初に結論を示す。設定済みでも未起動のジョブに対し、`getJobInstanceCount` が `NoSuchJobException` を投げてしまう。
   - 次の用語に1〜2文の補足を付ける。
     - `JobRegistry`
     - `JobInstance` と `StepExecution` の違い
     - `JobRepository` / `JobExplorer` / DAO の役割
     - `startLimit`
   - 表を1つ入れ、「実行履歴あり」「設定済みだが未実行」「存在しない名前」の3状態で、旧 `getJobInstanceCount` と新 `countJobInstances` の結果を比べる。
   - ステップ側は事情が違うことを明記する。diff で見える `SimpleJobExplorer` の旧実装は存在確認が TODO のままで、例外を投げていなかった。

4. **「原因」を書く。** 次の2点に分ける。
   - 直接原因：この層から見えるのは永続化された実行履歴だけで、「不明」と「未実行」を区別できない。
   - 設計上の問題：例外クラスの配置により、repository ↔ launch、repository ↔ step のパッケージ循環が生じている。

5. **「対応方針」を書く。**
   - 旧メソッドと新メソッドの対応表を、対象の型、戻り値、例外、削除予定つきで載せる。
   - 内部の呼び出し元2か所の変更前後を説明する。
   - 読者への影響を具体的に書く。
     - 旧メソッドの利用箇所は新メソッドへ置き換える。
     - `NoSuchJobException` の捕捉で存在を判定していたコードは、0件の判定に変わる。ただし0件は「ジョブが存在しない」ことを意味しない。
     - `JobRepository` などを独自実装している場合は、新メソッドの実装が必要になる。インターフェースの既定実装は `UnsupportedOperationException` を投げ、フレームワーク内部は既に `countStepExecutions` を呼んでいるためである。

6. **issue 本文と diff の齟齬を確認し、「対応方針」内に明記する。**

   | 論点 | issue 本文 | diff |
   |---|---|---|
   | `SimpleStepHandler` の旧動作 | `NoSuchStepException` を捕捉して 0 として扱う | 変更前は `JobRestartException` に包んで再スロー |
   | `StepExecutionDao` | `getStepExecutionCount` を持つ対象として挙げる | 変更なし。`whatsnew.adoc` の非推奨一覧にもない |
   | 機能的な破壊的変更なし | 内部移行の方針として明記 | 標準実装では概ね整合するが、独自実装には手順5の影響がありうる |
   | `throws` 契約の削除と循環の解消 | 最終目標 | 今回は非推奨化まで。旧メソッドの `throws` は残り、循環は完全には解消していない |
   | 存在検証は `JobOperator` に留める | 方針として明記 | `JobOperator` の変更は含まれない |

7. **図（PlantUML）を入れる。** Markdown に埋め込み、最大2点とする。
   - 推奨：シーケンス図。未起動のジョブの件数を問い合わせたときの、旧メソッド（例外）と新メソッド（0）を対比する。
   - 任意：パッケージ依存の図。循環を文章だけで説明しにくい場合に限る。
   - 状態遷移図は使わない。実行状態の遷移に関する変更ではない。

8. **「バグの発生タイミング」を書く。**
   - 発生バージョンと混入コミットは「入力情報からは特定できない」とする。
   - 修正側の情報（6.1.0-M2、修正コミットのリンク）は、混入情報と区別して添える。

9. **表記を整える。** クラス名とメソッド名をバッククォートで囲み、入力にあるリンクを維持する。`#` 参照は実行契約の扱いに従う。

## 5. 検証方法

記事を入力2ファイルと突き合わせ、次を確認する。

- **構成**：4節がそろい、順序がガイドラインどおりである。
- **事実**：
  - メソッド名、例外名、バージョン（6.1 / 7.0）が diff と一致する。
  - 旧 `getJobInstanceCount` が例外を投げなくなった、と誤って書いていない。
  - 旧メソッドを「削除済み」と書いていない。
- **齟齬**：手順6の5点が、issue の記述と diff の事実を区別して書かれている。特に `SimpleStepHandler` の旧動作を確認する。
- **推測の排除**：未確認点を断定していない。修正コミットを混入コミットとして扱っていない。
- **読者適合**：用語補足が1〜2文に収まり、アップグレード時に確認すべきことが具体的に分かる。
- **表示**：PlantUML の開始/終了記述とコードブロックが閉じており、図の内容が本文と矛盾しない。表の列崩れやリンク切れがない。
- **実行契約**：出力先、AI明示、`#` 参照の扱いが writer への指示と一致する。
