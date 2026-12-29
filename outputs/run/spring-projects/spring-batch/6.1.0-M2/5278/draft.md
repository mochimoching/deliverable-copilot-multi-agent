## 課題概要

対象issue: [#5278 ステップがBeanとして定義されておらず、名前も割り当てられていない場合にステップ名がnullになる](https://github.com/spring-projects/spring-batch/issues/5278)

ステップをBeanとして定義せず、名前も指定しないと、ステップ名が`null`になるバグです。JDBCベースの`JobRepository`を使っている場合は、**ジョブ自体が失敗します**。

- **発生条件**: ステップがBeanではなく、かつ名前も指定していない
- **期待する動作**: ステップ名がデフォルトでクラス名になる
- **実際の動作**: ステップ名が`null`になる

たとえば、次のようにジョブの`@Bean`メソッドの中でステップを直接組み立て、`StepBuilder`に名前を渡していないケースが該当します（issueの再現コードから抜粋）。

```java
@Bean
public Job job(JobRepository jobRepository) {
	Step step = new StepBuilder(jobRepository).tasklet(/* 省略 */).build(); // 名前を指定していない
	return new JobBuilder(jobRepository).start(step).build();
}
```

実行すると、ログのステップ名が`[null]`になります。

```
INFO  o.s.batch.core.job.SimpleStepHandler - Executing step: [null]
INFO  o.s.batch.core.step.AbstractStep - Step: [null] executed in 4ms
```

### ログの見た目だけの問題ではない

`JobRepository`は、ジョブやステップの実行状況を記録・参照するためのコンポーネントです。JDBCベースの場合、ステップの実行記録は`BATCH_STEP_EXECUTION`テーブルに保存されます。このテーブルの`STEP_NAME`列は`NOT NULL`のため、`SimpleJobRepository.createStepExecution()`は`null`のステップ名を`IllegalArgumentException`で拒否します。

| ケース | ステップ名 | 結果 |
|---|---|---|
| issueのログの例（`JobRepository`の種類は明記なし） | `null` | ログに`[null]`と出るが、ジョブは`COMPLETED`で終わる |
| JDBCベースの`JobRepository`を使う場合 | `null` | `IllegalArgumentException`が発生し、ジョブが失敗する |

JDBCベースの`JobRepository`を使う場合の、修正前後の流れは次のとおりです（説明用に簡略化しています）。

```plantuml
@startuml
participant "ジョブ定義" as Config
participant "StepBuilderHelper" as Helper
participant "AbstractStep" as Step
participant "SimpleStepHandler" as Handler
participant "SimpleJobRepository" as Repo

== ステップの組み立て（名前の指定なし） ==
Config -> Helper : ステップを組み立てる
activate Helper
alt 修正前
  Helper -> Helper : enhance(step)
  note right of Helper : 名前を補完しないため null のまま
else 修正後
  Helper -> Helper : enhance(step)
  Helper -> Step : setName(クラスの単純名)
end
Helper --> Config : ステップ
deactivate Helper

== ジョブの実行 ==
Handler -> Repo : createStepExecution()
alt 修正前（ステップ名が null）
  Repo --> Handler : IllegalArgumentException
  note over Handler, Repo : ジョブが失敗する
else 修正後（ステップ名あり）
  Repo --> Handler : ステップの実行記録を作成
end
@enduml
```

## 原因

ステップの組み立て時に、名前が未設定の場合の補完処理がなかったためです。

`StepBuilderHelper`は、ステップ用ビルダーの共通処理を持つ基底クラスです。その`enhance(AbstractStep step)`メソッドは、組み立て中のステップに`JobRepository`などの共通設定を反映します。修正前の`enhance()`はステップ名が`null`かどうかを確認しておらず、名前のないステップがそのまま実行に進んでいました。

## 対応方針

修正は[PR #5299](https://github.com/spring-projects/spring-batch/pull/5299)で行われています。

### 変更内容

`StepBuilderHelper`の`enhance()`の先頭に、ステップ名が`null`ならクラスの単純名（パッケージ名を含まないクラス名）を設定する処理を追加しました。

```java
if (step.getName() == null) {
	step.setName(step.getClass().getSimpleName());
}
```

- 補完するのは名前が`null`のときだけです。すでに設定されている名前は上書きされません。
- 使われるのは、組み立てられた**ステップの実装クラス**の名前です。ジョブ定義クラスや`Tasklet`の名前ではありません。
- テストクラス`StepBuilderHelperTests`も追加されました。名前のない`JobStep`を`enhance()`に渡すと、ステップ名がクラスの単純名になることを確認しています。

### issue本文とdiffの照合

両者に矛盾はありませんが、次の点を補足します。

- issueの記述は「クラス名」のみですが、実装では完全修飾名ではなく単純名（`getSimpleName()`）を採用しています。
- 追加テストは`enhance()`を直接検証するものです。issueの再現コードや、JDBCベースの`JobRepository`でジョブが失敗するケースは、テストの対象に含まれていません。

### 実務での影響

- 影響を受けるのは、ステップをBeanにせず、名前も付けていないジョブです。`new StepBuilder(jobRepository)`のように名前を渡していない箇所がないか確認するとよいでしょう。
- ステップ名を明示していれば、このバグの条件には該当しません。
- 修正後の既定名はクラスの単純名なので、同じ実装クラスの名前なしステップが複数あると、同じ名前になります。ログや実行記録で区別しにくくなると考えられるため、名前を明示するほうが無難です（diffからの推測で、issueに記載された推奨事項ではありません）。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: issueに明記がなく、最初に発生したバージョンは特定できません。`for: backport-to-6.0.x`ラベルが付いているため、6.0.x系も影響を受けると推測されます。
- **バグが発生したコミット**: issueにもdiffにも情報がなく、特定できないためリンクは記載していません。

なお、修正側のマイルストーンは6.1.0-M2です。6.0.x系へのバックポートが実施済みか、どのバージョンに含まれるかは、入力情報からは確認できません。
