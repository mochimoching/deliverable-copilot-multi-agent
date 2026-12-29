## 課題概要

[#5142](https://github.com/spring-projects/spring-batch/issues/5142) は、`StepExecution` の簡易メソッド `getJobExecutionId()` と `getJobParameters()` を非推奨にし、`getJobExecution()` を経由するアクセスに統一しようという提案です。

ただし、**入力の diff（[PR #5533](https://github.com/spring-projects/spring-batch/pull/5533)）で非推奨になっているのは、これらとは別の `JobExecution.getJobInstanceId()` です。** 詳細は「対応方針」で説明します。

### 何が問題なのか

`StepExecution` からジョブ実行の情報を取得する方法が複数あり、どれを使うべきかが明確ではありません。

| 取得したいデータ | 簡易メソッド | 標準的な方法（issue の推奨） |
|---|---|---|
| ジョブ実行の ID | `stepExecution.getJobExecutionId()` | `stepExecution.getJobExecution().getId()` |
| ジョブパラメータ | `stepExecution.getJobParameters()` | `stepExecution.getJobExecution().getJobParameters()` |

issue では、同じ概念への公開された入口が複数あることで、次の問題が生じると指摘しています。

- API の公開範囲が必要以上に大きくなる
- フレームワークとユーザーアプリケーションの全体で、使い方が不統一になる

### 補足：3つのクラスの関係

`JobInstance` は「ジョブ名と識別用パラメータで決まる論理的な実行単位」、`JobExecution` は「その1回ごとの実行」です。失敗したジョブをリスタートすると、同じ `JobInstance` に新しい `JobExecution` が追加されます。

```plantuml
@startuml
hide empty members

class StepExecution {
  +getJobExecution()
  +getJobExecutionId()
  +getJobParameters()
}
class JobExecution {
  +getId()
  +getJobParameters()
  +getJobInstance()
  +getJobInstanceId()
}
class JobInstance {
  +getId()
}

StepExecution --> JobExecution : getJobExecution()
JobExecution --> JobInstance : getJobInstance()

note left of StepExecution
  【issue の提案対象】
  getJobExecutionId()
  getJobParameters()
  JobExecution のデータへの近道
end note

note left of JobExecution
  【diff で非推奨化】
  getJobInstanceId()
  JobInstance の ID への近道
end note
@enduml
```

> **注意**：issue には `stepExecution.getJobExecution().getJobInstance().getId()` も取得方法の一例として並んでいますが、これが返すのは `JobInstance` の ID です。`JobExecution` の ID とは別物なので、置き換えの際に混同しないようにしてください。

## 原因

不具合ではなく、API 設計上の冗長さが背景です。

- `StepExecution` の2つの簡易メソッドは、内部の `jobExecution` に処理を渡すだけの薄いラッパーで、これらがなければ実現できないことはありません。
- コード自体にも `// TODO What is the added value of that?`（これの付加価値は何か）というコメントがあり、必要性が疑問視されていました。
- フレームワーク内の `StepExecutionUtils` や `MessageChannelPartitionHandler` などでは、すでに `getJobExecution().getId()` の形が使われています。

issue では、イミュータブルな（生成後に状態を変更しない）ドメインモデルエンティティを導入したリファクタリング [spring-projects/spring-batch@90d8959](https://github.com/spring-projects/spring-batch/commit/90d8959) に関連する要望とされています。

## 対応方針

### issue の提案

1. `StepExecution` の `getJobExecutionId()` と `getJobParameters()` に `@Deprecated(since = "6.0", forRemoval = true)` を付ける
2. フレームワーク内のコードを、`getJobExecution()` を経由する書き方に統一する
3. 7.x で両メソッドを削除する

`forRemoval = true` は、将来の削除を前提とした非推奨を表します。使用箇所をコンパイルすると、通常の非推奨より強い「削除予定」の警告が出ます。

### diff（PR #5533）の変更内容

**非推奨化**

- `JobExecution` の `getJobInstanceId()` に `@Deprecated(since = "6.1", forRemoval = true)` を追加しました。Javadoc には、代わりに `getJobInstance().getId()` を使うことと、7.0 で削除予定であることが記載されています。
- 同メソッドにあった、DAO 実装での必要性を疑問視する TODO コメントは削除されました。

**呼び出し箇所の置き換え**

次のクラスで、`getJobInstanceId()` の呼び出しを `getJobInstance().getId()` に置き換えています。

- `MongoJobInstanceDao`：`JobExecution` から `JobInstance` を取得する処理
- `ChunkMessageChannelItemWriter`：内部で `JobInstance` の ID を返す処理（この内部の `getJobInstanceId()` 自体は残り、非推奨にもなっていません）
- `StagingItemReader` と `StagingItemWriter`（サンプル）：ステージングデータの読み書きで `JobInstance` の ID を SQL に渡す処理

関連するテストコードも同様に修正されています。

### issue と diff の齟齬

| 観点 | issue の提案 | diff の変更 |
|---|---|---|
| 対象 | `StepExecution` の `getJobExecutionId()` と `getJobParameters()` | `JobExecution` の `getJobInstanceId()` |
| `since` | 6.0 | 6.1 |
| 削除時期 | 7.x | 7.0 |

「薄い簡易メソッドをやめ、オブジェクトの参照をたどる方法に統一する」という方向性は共通していますが、対象のメソッドは異なります。**`StepExecution` の2つのメソッドが非推奨になったことは、この diff では確認できません。** 別の変更で対応されたのか、対象が異なる理由は何かも、入力の情報からは不明です。

### 業務への影響

自作の Reader、Writer、リスナー、DAO などで次のメソッドを使っていないか検索しておくと、アップグレード時の対応がスムーズです。いずれも置き換え前後で取得できる値は同じです。

| 現在の書き方 | 置き換え後 | 状況 |
|---|---|---|
| `jobExecution.getJobInstanceId()` | `jobExecution.getJobInstance().getId()` | diff で非推奨化を確認 |
| `stepExecution.getJobExecutionId()` | `stepExecution.getJobExecution().getId()` | issue の提案（diff では未確認） |
| `stepExecution.getJobParameters()` | `stepExecution.getJobExecution().getJobParameters()` | issue の提案（diff では未確認） |

非推奨の段階ではメソッドは残っているため、すぐに動かなくなるわけではありません。ただし、削除後のバージョンではコンパイルエラーになるため、早めに置き換えておくと安全です。コンパイラの警告をエラーとして扱う設定（`-Werror` など）のプロジェクトでは、非推奨化の時点でビルドが失敗する可能性があります。
