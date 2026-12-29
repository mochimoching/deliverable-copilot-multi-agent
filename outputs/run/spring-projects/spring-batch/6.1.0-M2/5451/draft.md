## 課題概要

チャンク指向ステップを組み立てる `ChunkOrientedStepBuilder` の `listener(Object)` に、`@BeforeStep` / `@AfterStep` **だけ**を持つリスナーを渡すと、登録されずに無視されるバグです。リスナーに書いたステップ開始時・終了時の処理は実行されません。

**アノテーションベースのリスナーとは**: `StepExecutionListener` などのインターフェースを実装する代わりに、普通のクラス（POJO）のメソッドに `@BeforeStep` などを付けてリスナーにする方式です。`listener(Object)` は、渡されたオブジェクトからこれらのアノテーションが付いたメソッドを探します。

同じオブジェクトが `@BeforeRead` などのチャンク/アイテム用アノテーションも持っていれば、登録されます。

| リスナーが持つアノテーション | 修正前 | 修正後 |
|---|---|---|
| ステップ用（`@BeforeStep` / `@AfterStep`）のみ | **登録されない** | 登録される |
| ステップ用 + チャンク/アイテム用（`@BeforeRead` など） | 登録される | 登録される |

問題が起きるコードの要点は次のとおりです（issue の再現コードから抜粋）。

```java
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

このメソッドは、対象のアノテーションが付いたメソッドをリフレクションで探し、集合（`Set<Method>`）に集めます。ステップ用アノテーションしか持たないリスナーではこの集合が空になり、登録に至りません（集合が空だと登録されないという点は、issue のコメントでの説明に基づきます）。

```plantuml
@startuml
start
:listener(Object) を呼び出す;
:チャンク/アイテム用アノテーションの
メソッドを探して集合に追加;
note right
  修正後は @BeforeStep / @AfterStep も
  探す対象に含まれる
end note
if (集合が空か？) then (はい)
  :リスナーは登録されない;
  note left
    修正前は、ステップ用のみの
    リスナーがここに該当
  end note
  :ステップを実行しても
  リスナーは呼ばれない;
else (いいえ)
  :リスナーを登録する;
  :ステップ実行時に
  リスナーが呼ばれる;
endif
stop
@enduml
```

コメント投稿者によれば、`StepBuilderHelper#listener(Object)` は以前からこの2つのアノテーションを処理しています。投稿者はこの差を、意図的な変更ではなく、新しいビルダーで持ち込まれた不整合だろうと推測しています。

## 対応方針

### 変更内容（diff の解析結果）

- **本体の修正**: `ChunkOrientedStepBuilder` の `listener(Object)` に、`BeforeStep.class` と `AfterStep.class` が付いたメソッドを探して集合に加える処理を追加しました。変更はこの2行と、対応する import だけです。

  ```java
  Set<Method> listenerMethods = new HashSet<>();
  listenerMethods.addAll(ReflectionUtils.findMethod(listener.getClass(), BeforeStep.class)); // 追加
  listenerMethods.addAll(ReflectionUtils.findMethod(listener.getClass(), AfterStep.class));  // 追加
  listenerMethods.addAll(ReflectionUtils.findMethod(listener.getClass(), BeforeChunk.class));
  // 以降、既存のアノテーションが続く
  ```

- **テストの追加**: `ChunkOrientedStepTests` に `testStepAnnotationBasedListenerRegisteredWithChunkOrientedStepBuilder` を追加しました。両アノテーションだけを持つリスナーを登録し、それぞれのメソッドが1回ずつ呼ばれることを確認します。

### issue 本文と diff の齟齬

修正の方向性に齟齬はありません。補足は次の2点です。

- issue の再現コードは `@BeforeStep` だけを検証していますが、追加テストは `@AfterStep` も検証しています。
- 解決コミットとしてコメントで示されているのは `fa9ad1bb36c5d9d55e77ba02abf51bf6283a10f3` で、今回解析した diff の出典は [PR #5452](https://github.com/spring-projects/spring-batch/pull/5452) です。両者の内容が同一かどうかは、入力情報からは確認できません。

### アップグレード時の確認点

- **該当するリスナーの有無**: `ChunkOrientedStepBuilder` の `listener(Object)` に、`@BeforeStep` / `@AfterStep` だけを持つ POJO を渡していないか確認してください。
- **修正後の挙動の変化**: 該当する場合、これまで呼ばれていなかったメソッドが修正版では呼ばれるようになります。別の方法で処理を補っているなら、二重に実行されないかも確認しておくと安心です。
- **対象バージョン**: マイルストーンは 6.1.0-M2 です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.x のどのバージョンに取り込まれるかは入力情報からは分かりません。

## バグの発生タイミング

- **バグの発生した Spring Batch のバージョン**: 6.0.4（報告者の環境。Java 21）。どのバージョンから発生していたかは、入力情報からは特定できません。
- **バグが発生したコミット**: 入力情報からは特定できないため、リンクは記載していません。

なお、解決コミットは [fa9ad1bb36c5d9d55e77ba02abf51bf6283a10f3](https://github.com/spring-projects/spring-batch/commit/fa9ad1bb36c5d9d55e77ba02abf51bf6283a10f3) です（バグを発生させたコミットではありません）。
