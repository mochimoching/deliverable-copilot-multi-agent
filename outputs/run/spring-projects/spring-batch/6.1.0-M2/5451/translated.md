*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:08:43に生成されました）*

# @BeforeStep/@AfterStepメソッドがChunkOrientedStepBuilder#listener(Object)で無視される

**Issue番号**: #5451
**状態**: closed | **作成者**: acktsap | **作成日**: 2026-07-07
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5451

## 内容

既存の課題を検索し、[#5092](https://github.com/spring-projects/spring-batch/issues/5092)、[#5094](https://github.com/spring-projects/spring-batch/issues/5094)、[#5347](https://github.com/spring-projects/spring-batch/issues/5347) といったリスナー登録に関連する課題は見つかりましたが、この特定のケースと重複するものは見つかりませんでした。

**バグの説明**

`ChunkOrientedStepBuilder#listener(Object)`は、`@BeforeStep`または`@AfterStep`メソッドのみを宣言しているアノテーションベースのリスナーを無視します。

同じオブジェクトでも、`@BeforeRead`など、チャンク/アイテム用の別のリスナーアノテーションも持っている場合は登録されます。

**環境**

Spring Batch: 6.0.4
Java: 21

**再現手順**

ステップレベルのリスナーアノテーションのみを持つPOJOを、チャンク指向ステップに登録します。

```java
AtomicInteger called = new AtomicInteger();

Object listener = new Object() {

    @BeforeStep
    public void beforeStep(StepExecution stepExecution) {
        called.incrementAndGet();
    }

};

ChunkOrientedStep<String, String> step = new StepBuilder("step", new ResourcelessJobRepository())
        .<String, String>chunk(1)
        .reader(new ListItemReader<>(List.of("item")))
        .writer(chunk -> {
        })
        .listener(listener)
        .build();

step.execute(new StepExecution("step", new JobExecution(1L, new JobInstance(1L, "job"), new JobParameters())));

assertThat(called).hasValue(1); // currently 0
```

**期待される動作**

`@BeforeStep`および`@AfterStep`メソッドは、`ChunkOrientedStepBuilder#listener(Object)`によって検出されるべきです。

**最小限の完全な再現可能な例**

上記のスニペットでこの課題を再現できます。


## コメント

### コメント 1 by seonwooj0810 (2026-07-15)

この件に対するPRを受け付けていただくことは可能でしょうか？

根本原因は局所的なもののようです。`ChunkOrientedStepBuilder#listener(Object)`は、チャンク/アイテム用のアノテーション（`@BeforeChunk`、`@BeforeRead`、`@BeforeWrite`、…）をスキャンしますが、ステップレベルの`@BeforeStep`/`@AfterStep`はスキャンしません。そのため、これらのみを宣言しているPOJOではメソッドの集合が空になり、登録されることがありません。`StepBuilderHelper#listener(Object)`はすでにこれらを処理している（スキャン対象に`BeforeStep.class`/`AfterStep.class`を追加している）ため、これは意図的な変更ではなく、新しいビルダーによって持ち込まれた不整合のように思われます。

修正を歓迎していただけるのであれば、不足している2つのアノテーションをスキャン対象に追加し、報告者の再現コードに基づく回帰テストでカバーします。


### コメント 2 by fmbenhassine (2026-08-26)

fa9ad1bb36c5d9d55e77ba02abf51bf6283a10f3 で解決しました。
