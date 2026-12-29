*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:50:08に生成されました。*

# リポジトリ/DAOレベルのカウントメソッドではジョブ/ステップの存在を正しく検証できない

## 課題概要

`JobRepository` などのカウントメソッドが、「存在しないジョブ/ステップ」と「まだ一度も実行されていないジョブ/ステップ」を区別できないという課題です。

代表例は `getJobInstanceCount(String jobName)` です。正しく設定されたジョブでも、一度も起動していなければ `NoSuchJobException` がスローされます。本来は「0件」と答えればよい場面で、「そのようなジョブはない」と誤って報告してしまいます。

影響を受けるのは、件数取得メソッドを直接呼んでいるコードと、`JobRepository` などの独自実装です。旧メソッドは 6.1 で非推奨となり、7.0 で削除される予定です（詳細は「利用者への影響」を参照）。

**ジョブの状態ごとの結果（JDBC / MongoDB 用 DAO の場合）**

| ジョブの状態 | 従来の `getJobInstanceCount` | 新しい `countJobInstances` |
|---|---|---|
| 実行履歴あり | 件数を返す | 件数を返す |
| 設定済みだが未実行 | `NoSuchJobException`（誤検知） | `0` を返す |
| 存在しない名前 | `NoSuchJobException` | `0` を返す |

`SimpleJobExplorer`（実行履歴を参照する `JobExplorer` の実装）の従来の実装では、ステップ側の `getStepExecutionCount` で例外による誤検知は起きません。`NoSuchStepException` をスローしうると宣言されていますが、実際には存在確認をせずに件数を返していました。

## 原因

**直接の原因：実行履歴だけではジョブやステップの存在を判定できない**

リポジトリ/DAO 層から見えるのは、永続化された実行履歴だけです。`JobRegistry`（アプリケーションが認識しているジョブの登録簿。未実行のジョブも把握できる）にも、ジョブに宣言されたステップの構成にもアクセスできません。それにもかかわらず、`JdbcJobInstanceDao` や `MongoJobInstanceDao` は「履歴にジョブ名がない＝不明なジョブ」と推測し、例外をスローしていました。

**設計上の問題：パッケージの循環依存**

例外クラスの置き場所が原因で、パッケージ同士が互いに依存し合っています。下位の `repository` が、上位の `launch` や `step` の例外クラスを使っているためです。これはフレームワーク内部の設計上の問題であり、利用者のコードが直接対応するものではありません。

- **repository ↔ launch**：`NoSuchJobException` は `org.springframework.batch.core.launch` にありますが、`repository` パッケージが使用しています。一方、`launch.support` は `repository` に依存しています。
- **repository ↔ step**：`NoSuchStepException` は `org.springframework.batch.core.step` にありますが、`repository` パッケージが使用しています。一方、`step` は `repository` に依存しています。

issue では、存在の検証はジョブの開始/再起動時に `JobOperator`（ジョブの起動や再起動などを担う、レジストリを利用できる層）が行うべきものと整理されています。

## 対応方針

チェック例外を伴わない新メソッドを追加し、既存メソッドは 6.1 で非推奨、7.0 で削除予定とします（[修正コミット db57cf5](https://github.com/spring-projects/spring-batch/commit/db57cf5f3e8a2f6d7bd026f31536bce25c26c366)）。

### 新旧メソッドの対応

| 非推奨となるメソッド | 代替メソッド | 対象の型 | 該当なしの場合（代替メソッド） |
|---|---|---|---|
| `getJobInstanceCount(String)` | `countJobInstances(String)` | `JobRepository`、`JobExplorer`、`JobInstanceDao` | `0` |
| `getStepExecutionCount(JobInstance, String)` | `countStepExecutions(JobInstance, String)` | `JobRepository`、`JobExplorer` | `0` |

### 実装クラスの変更

- **`JdbcJobInstanceDao` / `MongoJobInstanceDao`**：`countJobInstances` は、ジョブ名の存在を確認せずに件数だけを返します。従来の `getJobInstanceCount` は、名前を確認して例外をスローする動作を維持したまま、件数の取得を新メソッドに委譲します。
- **`SimpleJobExplorer`**：新メソッド2つを追加し、処理を DAO に委譲します。`getStepExecutionCount` にあった存在確認の TODO コメントは削除されました。
- **`ResourcelessJobRepository`**（実行履歴を永続化しない実装）：`countJobInstances` は、ジョブ名が一致すれば `1`、しなければ `0` を返します。`countStepExecutions` は、認識していない `JobInstance` を渡されると従来どおり `IllegalStateException` をスローします。

### フレームワーク内部の呼び出し元の変更

どちらも `countStepExecutions` を使うようになり、`NoSuchStepException` の try/catch が不要になりました。

| クラス | 用途 | 変更前の例外処理 |
|---|---|---|
| `SimpleStepHandler` | `shouldStart` で、ステップの実行回数が `startLimit`（同じ `JobInstance` 内でステップを開始できる回数の上限）未満かを判定 | `JobRestartException` に包んで再スロー |
| `JobFlowExecutor` | `isStepRestart` で、過去に実行があるかを判定 | `false` を返す |

このほか、`whatsnew.adoc` の 6.1 の非推奨一覧に、対象メソッドと代替メソッドが追記されました。

### 利用者への影響

- **対象メソッドを直接呼び出しておらず、`JobRepository` なども独自実装していない場合**：今回の変更に伴うコード修正は不要です。
- **`JobRepository`、`JobExplorer`、`JobInstanceDao` を独自に実装している場合**：新メソッドのインターフェース側の既定実装は `UnsupportedOperationException` をスローします。`SimpleStepHandler` と `JobFlowExecutor` はすでに `JobRepository#countStepExecutions` を呼び出すため、オーバーライドしていないとジョブの実行時に失敗する可能性があります。型ごとに次のメソッドをオーバーライドしてください。
  - `JobRepository` と `JobExplorer` の独自実装：`countJobInstances` と `countStepExecutions`
  - `JobInstanceDao` の独自実装：`countJobInstances`
- **旧メソッドを呼び出している場合**：6.1 では引き続き動作し、`getJobInstanceCount` が例外をスローする動作も変わりません。未実行のジョブでの誤検知を避けるには、新メソッドへの置き換えが必要です。7.0 での削除に備え、早めの移行をお勧めします。
- **`NoSuchJobException` の捕捉でジョブの有無を判定している場合**：新メソッドは例外をスローしないため、判定方法の見直しが必要です。件数を知りたいだけなら `countJobInstances` を使います。ジョブが定義済みかを確かめたいなら、実行履歴ではなく `JobRegistry` に登録されているかで判定します。`0` は「実行履歴がない」という意味で、「ジョブが存在しない」という意味ではありません。

### issue 本文と diff の齟齬・差分

- **`SimpleStepHandler` の従来の動作**：issue 本文では、[#5257](https://github.com/spring-projects/spring-batch/issues/5257) の修正により `NoSuchStepException` を捕捉して 0 として扱うとされています。しかし diff では、変更前のコードは `JobRestartException` に包んで再スローしており、記述と一致しません。
- **`throws` 契約の削除**：issue 本文では最終的な目標とされています。diff では今回は非推奨化までで、旧メソッドの `throws` は残ります。そのため、循環依存も旧メソッドの削除までは完全には解消しないと考えられます。

### 関連する課題

- [#5124](https://github.com/spring-projects/spring-batch/issues/5124)
- [#5252](https://github.com/spring-projects/spring-batch/issues/5252)

## バグの発生タイミング

- **バグの発生した Spring Batch のバージョン**：issue 本文に記載がなく、入力情報からは特定できません。
- **バグが発生したコミット**：issue 本文と diff に記載がなく、入力情報からは特定できません。

参考として、修正側の情報は次のとおりです（バグの混入時期を示すものではありません）。

- 修正のマイルストーン：6.1.0-M2
- 修正コミット：[db57cf5](https://github.com/spring-projects/spring-batch/commit/db57cf5f3e8a2f6d7bd026f31536bce25c26c366)
