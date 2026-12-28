*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:49:47に生成されました。*

# 6.0.6以降、ジョブスコープのステップがフロー開始前にインスタンス化され、jobExecutionContextの遅延バインディングが機能しなくなる

## 課題概要

Spring Batch 6.0.5 では動いていたフロー形式のジョブが、6.0.6 / 6.1.0 では失敗する、または値が `null` のまま実行されることがあるというリグレッションです（[#5680](https://github.com/spring-projects/spring-batch/issues/5680)）。

影響を受けるのは、次の両方に当てはまるジョブです。

- `FlowJob` として実行される（再現コードでは `JobBuilder` の `.flow(...).next(...).end()` で組み立てている）。`.flow(...)` で始めるジョブや `.on(...).to(...)` で分岐するジョブは `FlowJob` になり、該当します。`.start(step).next(step).build()` だけの直列ジョブは `SimpleJob` になり、`FlowJob#doExecute` にあるこのチェック（「原因」で説明する重複ステップ名のチェック）を通りません。
- 先行ステップが `jobExecutionContext` に格納した値を、`@JobScope` のステップが `@Value("#{jobExecutionContext['...']}")` で受け取っている

**用語の補足**

- **`@JobScope` とスコープ付きプロキシ**: `@JobScope` を付けた Bean は、ジョブの実行ごとに生成されます。ジョブ定義に渡されるのは代理のプロキシで、メソッドが初めて呼ばれたときに本体（ターゲット Bean）が作られます。
- **遅延バインディング**: `#{jobExecutionContext[...]}` などの式を、アプリケーション起動時ではなく、ターゲット Bean の生成時に評価して値を注入する仕組みです。
- **スコープ付きステップ**: `@JobScope` などのスコープを付けて定義した `Step` の Bean です。
- **`FlowJob`**: 条件分岐やネストしたフローを含む、フロー形式のジョブを実行するクラスです。

再現コードでは、`producerStep` が `value` に `"hello"` を格納し、後続の `consumerStep`（`@JobScope`）がそれを受け取ります。バージョンによる違いは、`consumerStep` が生成されるタイミングです。

```plantuml
@startuml
participant "FlowJob" as Job
participant "producerStep" as Producer
participant "consumerStep\n(プロキシ)" as Proxy
participant "JobScope" as Scope
participant "jobExecutionContext" as Ctx

== 6.0.5：正常 ==
Job -> Producer : 実行
Producer -> Ctx : value = "hello" を格納
Job -> Proxy : フローが到達
Proxy -> Scope : ターゲットBeanを取得
Scope -> Ctx : value を参照
Ctx --> Scope : "hello"
note right of Scope : "hello" を注入して生成

== 6.0.6 / 6.1.0：不具合 ==
Job -> Proxy : 重複チェックのため getName()
Proxy -> Scope : ターゲットBeanを取得
Scope -> Ctx : value を参照
Ctx --> Scope : null（未格納）
note right of Scope : null を注入して生成し、キャッシュ
Job -> Producer : 実行
Producer -> Ctx : value = "hello" を格納
Job -> Proxy : フローが到達
Proxy -> Scope : ターゲットBeanを取得
note right of Scope : キャッシュ済みのBeanを返す\n（値は null のまま）
@enduml
```

※ 6.0.6 / 6.1.0 の図は、Bean の生成時に例外が発生しない場合の流れです。

再現コードでは `Objects.requireNonNull` で値を検査しているため、`producerStep` の実行前に `BeanCreationException` が発生してジョブが失敗します。**このような検査がなければ、ステップは `null` を保持したまま実行されます**。エラーにならずに誤った処理が進むおそれがあるため、業務ではこちらのほうが気づきにくく、注意が必要です。

## 原因

6.1.0 で追加され、6.0.6 にもバックポートされた「重複ステップ名のチェック」が、副作用としてスコープ付きステップを早期に生成していました。

1. `FlowJob#doExecute` が、フローの開始前に `warnOnDuplicateStepNames()` を呼び出す。
2. このチェックが、ネストしたフローも含む全ステップの `getName()` を呼び出す。`@JobScope` のステップではプロキシを経由するため、ターゲット Bean がその場で生成される。
3. この時点では先行ステップが未実行なので、`#{jobExecutionContext[...]}` は `null` と評価され、そのまま注入される。
4. 生成された Bean はジョブスコープにキャッシュされるため、後でフローが到達したときも `null` のままになる。

このチェックは [#3757](https://github.com/spring-projects/spring-batch/issues/3757) で追加されたものです。リスタートはステップ名に依存するため、同じジョブ内で名前が重複していれば起動時に警告する、という目的でした。リスタート時はステップ名で前回の実行結果を探し、完了済みのステップをスキップするかどうかを決めるため、同名のステップがあると別のステップの結果と取り違えるおそれがあります。

メンテナーの fmbenhassine は、この副作用は意図したものではないとしています。`jobExecutionContext` を遅延バインディングするジョブスコープのステップがテストスイートになかったため、検出できなかったとのことです。

## 対応方針

**提供された diff（[PR [#5682](https://github.com/spring-projects/spring-batch/issues/5682)](https://github.com/spring-projects/spring-batch/pull/5682)）と、issue 上で最後に示された方針は一致していません。** 最終的にマージされたコミットは入力に含まれておらず、diff は採用されなかった案の可能性があります。そのため、両者を分けて記載します。

### issue 上の最終方針（2026-12-02 のコメント）

fmbenhassine は更新後の PR [#5682](https://github.com/spring-projects/spring-batch/issues/5682) をレビューし、警告を1つ出すにはコードが多すぎると判断しました。そのうえで次の折衷案を示し、自身が変更を担当するとしています。

- **スコープ付きステップがあるジョブ**: 重複チェックをスキップする。スキップしたことをユーザーに通知し、ステップ名が一意であることの確認を求める。
- **スコープ付きステップがないジョブ**: これまでと同じく、起動時に重複をチェックする。

### 利用者への影響と対処

- **アップグレード**: 報告者は、6.0.7（Spring Boot 4.1.4 経由）で、失敗していたジョブが回避策なしで完了することを確認しています。6.1.x 系については、マイルストーンは 6.1.1 ですが、動作確認の報告は入力にありません。
- **すぐに上げられない場合の回避策**: 値を `@JobScope` のステップに注入せず、タスクレット内で実行時に `jobExecutionContext` から読み取ります。

  ```java
  // @JobScope と @Value 引数を外す
  @Bean
  public Step consumerStep(JobRepository jobRepository, PlatformTransactionManager transactionManager) {
      return new StepBuilder("consumerStep", jobRepository)
          .tasklet((contribution, chunkContext) -> {
              String value = (String) contribution.getStepExecution()
                  .getJobExecution().getExecutionContext().get("value");
              // value を使った処理
              return RepeatStatus.FINISHED;
          }, transactionManager)
          .build();
  }
  ```

- **推奨される設計**: メンテナーは、ステップ自体にスコープを付けるのではなく、通常のステップとステップスコープのコンポーネントを使うことを推奨しています（[#3900](https://github.com/spring-projects/spring-batch/issues/3900)）。`Step` の Bean にはスコープを付けず、`Tasklet`、`ItemReader`、`ItemWriter` などの Bean に `@StepScope` を付けて、`@Value("#{jobExecutionContext['...']}")` で値を受け取る形です。この形なら、ステップ名を取得しても値の評価は起きません。
- **ステップ名の確認**: 最終方針どおりであれば、スコープ付きステップがあるジョブでは重複が自動検出されません。ジョブ内でステップ名が一意になっているかを自分で確認してください。

### diff（PR [#5682](https://github.com/spring-projects/spring-batch/issues/5682)）の内容

diff では、チェックを2段階に分ける変更を `FlowJob` に加えています。

- **ジョブ開始時**: スコープなしのステップを、全分岐を対象にチェックする。
- **フロー到達時**: スコープ付きステップをチェックする。Bean が生成される時点で行うため、遅延バインディングを妨げない。

警告は同名につき1回だけで、チェックの失敗ではジョブを失敗させません。

### 検討された案の比較

| 案 | スコープ付きステップの扱い | 利点 | 課題 |
|---|---|---|---|
| [#5681](https://github.com/spring-projects/spring-batch/issues/5681) | フローの終了後にチェック | 重複の報告を維持できる | 実行されない分岐のステップも生成し、そこで例外が出るとジョブが `FAILED` になる |
| [#5682](https://github.com/spring-projects/spring-batch/pull/5682) 当初案 | チェックから除外 | 6.0.5 の動作に戻る | スコープ付きステップが関わる重複を報告できない |
| [#5682](https://github.com/spring-projects/spring-batch/pull/5682) 更新版（提供された diff） | 到達時にチェック | 重複の報告を維持 | コード量、未実行の分岐は対象外 |
| issue 上の最終方針 | チェックを省略して通知 | シンプル | 利用者による確認が必要 |

## バグの発生タイミング

- **バグの発生した Spring Batch のバージョン**: 6.0.6 および 6.1.0（6.0.5 では正常に動作）
- **バグが発生したコミット**: 入力情報にはコミットのハッシュやリンクがなく、特定できません。起点となった変更は、[#3757](https://github.com/spring-projects/spring-batch/issues/3757) による重複ステップ名チェックの追加（6.1.0）と、その 6.0.x へのバックポートです。
