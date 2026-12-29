*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:10:31に生成されました。*

# @BeforeStep/@AfterStepメソッドがChunkOrientedStepBuilder#listener(Object)で無視される

## 課題概要

チャンク指向ステップを組み立てる `ChunkOrientedStepBuilder` の `listener(Object)` に、`@BeforeStep` / `@AfterStep` **だけ**を持つリスナーを渡すと、登録されずに無視されるバグです。リスナーに書いたステップ開始時・終了時の処理は実行されません。

`new StepBuilder(...).chunk(件数)` と書くと、内部で `ChunkOrientedStepBuilder` が使われます。

**アノテーションベースのリスナーとは**: `StepExecutionListener` などのインターフェースを実装する代わりに、普通のクラス（POJO）のメソッドに `@BeforeStep` などを付けてリスナーにする方式です。`listener(Object)` は、渡されたオブジェクトからこれらのアノテーションが付いたメソッドを探します。

同じオブジェクトが `@BeforeRead` などのチャンク/アイテム用アノテーションも持っていれば、登録されます。

| リスナーが持つアノテーション | 修正前 | 修正後 |
|---|---|---|
| ステップ用（`@BeforeStep` / `@AfterStep`）のみ | **登録されない** | 登録される |
| ステップ用 + チャンク/アイテム用（`@BeforeRead` など） | 登録される | 登録される |

問題が起きるコードの要点は次のとおりです（issue の再現コードから抜粋）。

```java
AtomicInteger called = new AtomicInteger();

Object listener = new Object() {

    @BeforeStep
    public void beforeStep(StepExecution stepExecution) {
        called.incrementAndGet(); // 修正前は呼ばれない
    }

};

ChunkOrientedStep<String, String> step = new StepBuilder("step", new ResourcelessJobRepository())
        .<String, String>chunk(1)
        .reader(new ListItemReader<>(List.of("item")))
        .writer(chunk -> {
        })
        .listener(listener)
        .build();
```

業務のバッチでは、たとえば `@BeforeStep` で初期化を行ったり、`@AfterStep` で件数の集計や後片付けを行ったりしている場合に、その処理が動かないことになります（一般的な利用例であり、issue に記載された事例ではありません）。

## 原因

`ChunkOrientedStepBuilder#listener(Object)` が探すアノテーションの一覧に、`@BeforeStep` と `@AfterStep` が含まれていなかったためです。

このメソッドは、対象のアノテーションが付いたメソッドをリフレクションで探し、集合（`Set<Method>`）に集めます。ステップ用アノテーションしか持たないリスナーではこの集合が空になり、登録に至りません（集合が空だと登録されないという点は、issue のコメントでの説明に基づきます）。修正後はこの2つも探すため、集合が空にならず登録されます。

コメント投稿者によれば、`StepBuilderHelper`（各種ステップビルダーの共通の親クラス）の `listener(Object)` は以前からこの2つのアノテーションを処理しています。投稿者は、`ChunkOrientedStepBuilder` だけがこの2つを探していないことを、意図的な変更ではなく、新しい `ChunkOrientedStepBuilder` で持ち込まれた不整合だろうと推測しています。

## 対応方針

### 変更内容

変更は [PR [#5452](https://github.com/spring-projects/spring-batch/issues/5452)](https://github.com/spring-projects/spring-batch/pull/5452) の diff に基づきます。

- **本体の修正**: `ChunkOrientedStepBuilder` の `listener(Object)` に、`BeforeStep.class` と `AfterStep.class` が付いたメソッドを探して集合に加える処理を追加しました。変更はこの2行と、対応する import だけです。

  ```java
  Set<Method> listenerMethods = new HashSet<>();
  listenerMethods.addAll(ReflectionUtils.findMethod(listener.getClass(), BeforeStep.class)); // 追加
  listenerMethods.addAll(ReflectionUtils.findMethod(listener.getClass(), AfterStep.class));  // 追加
  listenerMethods.addAll(ReflectionUtils.findMethod(listener.getClass(), BeforeChunk.class));
  // 以降、既存のアノテーションが続く
  ```

- **テストの追加**: `ChunkOrientedStepTests` に `testStepAnnotationBasedListenerRegisteredWithChunkOrientedStepBuilder` を追加しました。両アノテーションだけを持つリスナーを登録し、それぞれのメソッドが1回ずつ呼ばれることを確認します。

### アップグレード時の確認点

- **該当するリスナーの有無**: `.chunk(件数)` に続けて `.listener(...)` で POJO を渡している箇所を探し、その POJO が持つアノテーションが `@BeforeStep` / `@AfterStep` だけになっていないか確認してください。
- **修正後の挙動の変化**: 該当する場合、これまで呼ばれていなかったメソッドが修正版では呼ばれるようになります。別の方法で処理を補っているなら、二重に実行されないかも確認しておくと安心です。
- **すぐに上げられない場合**: `StepExecutionListener` インターフェースを実装したリスナーに書き換え、`listener(StepListener)` 側で登録する案があります。issue に記載された回避策ではないため、動作確認のうえで使ってください。
- **対象バージョン**: マイルストーンは 6.1.0-M2 です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.x のどのバージョンに取り込まれるかは、issue と PR の記載からは分かりません。

## バグの発生タイミング

- **バグの発生した Spring Batch のバージョン**: 6.0.4（報告者の環境。Java 21）。どのバージョンから発生していたかは、issue と PR の記載からは特定できません。
- **バグが発生したコミット**: issue と PR の記載からは特定できないため、リンクは記載していません。

なお、解決コミットは [fa9ad1bb36c5d9d55e77ba02abf51bf6283a10f3](https://github.com/spring-projects/spring-batch/commit/fa9ad1bb36c5d9d55e77ba02abf51bf6283a10f3) です（バグを発生させたコミットではありません）。PR [#5452](https://github.com/spring-projects/spring-batch/issues/5452) と同一内容かどうかは未確認です。
