*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 01:49:08に生成されました）*

# カスタムのヘッダー/フッターコールバックで追記が許可されている場合に有効なJSONを生成するようJsonFileItemWriterを修正

**Issue番号**: #5432
**状態**: closed | **作成者**: drexhage | **作成日**: 2026-06-19
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5432

## 内容

**バグの説明**

`org.springframework.batch.infrastructure.item.json.JsonFileItemWriter`を`setAppendAllowed(true)`で設定し、_カスタムのヘッダーまたはフッターコールバックを指定して_、同じ対象ファイルに対して複数回の実行（open → write → close）で使用すると、結果のファイルが有効なJSON配列になりません。つまり、 https://github.com/spring-projects/spring-batch/issues/5272 とほぼ同じですが、カスタムのヘッダーおよびフッターコールバックを使用する場合のものです。

**環境**

Spring Batch 5.2.6。ただし、6.0.4でも同じはずです

**再現手順**

https://github.com/spring-projects/spring-batch/issues/5272 のテストクラスを使用し、次のテストケースを追加します。

```java
    @Test
    void appendAllowedEntriesShouldNotCorruptJsonArray() throws Exception {
        JsonFileItemWriter<String> writer = new JsonFileItemWriter<>(this.resource,
                                                                     new JacksonJsonObjectMarshaller<>());

        writer.setAppendAllowed(true);
        writer.setHeaderCallback(hw -> hw.write("{\"entries\":["));
        writer.setFooterCallback(fw -> fw.write("]}"));

        writer.open(new ExecutionContext());
        writer.close();

        writer.open(new ExecutionContext());
        writer.write(Chunk.of("foo"));
        writer.close();

        writer.open(new ExecutionContext());
        writer.write(Chunk.of("bar"));
        writer.close();
   }
```

このテストは、次の無効な`test.json`を作成します。

```json
{"entries": "foo",
 "bar"]}
```


**期待される動作**

有効なJSONになることを期待します。この動作がサポートされるべきものかどうか、お知らせください。

---

私には、新しい`reopen`メソッドが何らかの形でこの文字を削除しているように見えます https://github.com/spring-projects/spring-batch/blob/91a81b6870657210b6eeb7c072958c0a134ed21c/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/json/JsonFileItemWriter.java#L137 。残念ながら、既存のファイルに追記したい場合にreopenの仕組みをオプトアウトすることはできませんが、ファイルに書きかけのJSONがすでに含まれている場合には、いくつか問題があるようです（この例ではヘッダーコールバックが原因ですが、他のユースケースにも当てはまります）。

## コメント

### コメント 1 by DragonFSKY (2026-06-20)

こんにちは。この課題に取り組みたいと思います。

現在のmainで問題を再現できました。これは`JsonFileItemWriter#reopen`の追記モードの処理に関連しているようです。カスタムのヘッダー/フッターコールバックを使用して作成された空の出力を再オープンすると、現在の切り詰めロジックがカスタムヘッダーの後の`[`を削除してしまうことがあり、そのため次の追記が不完全なラッパーに書き込まれます。

私の計画は、カスタムヘッダーの内容が前にある場合にその配列の開始を保持しつつ、既存のルート配列の動作は変更しないというものです。このケースのリグレッションテストも用意しています。

この方向性でよろしいでしょうか？よろしければ、PRを作成できます。

### コメント 2 by DragonFSKY (2026-06-20)

提案する修正を含む [#5433](https://github.com/spring-projects/spring-batch/issues/5433) を作成しました: https://github.com/spring-projects/spring-batch/pull/5433

### コメント 3 by fmbenhassine (2026-08-26)

[#5433](https://github.com/spring-projects/spring-batch/issues/5433) で解決しました
