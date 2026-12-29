*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 15:04:45に生成されました。*

# SkipListenerの契約とトランザクションスコープに関するリファレンスドキュメントを明確化

## 課題概要

`SkipListener`のAPI契約（Javadoc）とリファレンスドキュメントで、「リスナーがどのトランザクションの中で呼ばれ、そのトランザクションが最後にどうなるか」の説明が不完全で、誤解を招くという課題です（[#5494](https://github.com/spring-projects/spring-batch/issues/5494)）。当初は[#5436](https://github.com/spring-projects/spring-batch/issues/5436)で議論されていました。

`SkipListener`は、チャンク指向ステップでアイテムがスキップされたときに呼ばれるリスナーで、スキップしたアイテムを記録する用途でよく使われます。リファレンスの[SkipListeners and Transactions](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/intercepting-execution.html#skipListenersAndTransactions)には、これまで「`SkipListener`は常にトランザクションのコミット直前に呼ばれるため、リスナーが使うトランザクションリソースは`ItemWriter`の失敗でロールバックされない」という趣旨の保証が書かれていました。

しかし実際には、コールバックがロールバックされるトランザクションの中で呼ばれることがあります。旧記述を信じて、スキップしたアイテムをステップと同じトランザクションでDBに記録していると、**その記録がロールバックで消える可能性があります**。

### メソッドごとのトランザクション

| メソッド | 呼び出し時のトランザクション | そのトランザクションの結末 |
|---|---|---|
| `onSkipInRead` | チャンクの進行中トランザクション | 残りのアイテムの結果次第で、コミットまたはロールバック |
| `onSkipInProcess` | チャンクの進行中トランザクション | 残りのアイテムの結果次第で、コミットまたはロールバック |
| `onSkipInWrite` | チャンクスキャン中の単一アイテム用トランザクション | コールバックから戻った直後に**必ずロールバック** |

たとえば`onSkipInProcess`でスキップを記録した後、同じチャンクの別のアイテムの書き込みが失敗してチャンクがロールバックされると、同じトランザクションで書いた記録も消えます。

- **チャンクスキャン**: チャンクの書き込みに失敗したとき、アイテムを1件ずつ個別のトランザクションで再試行し、問題のあるアイテムを特定する処理です。

### `onSkipInWrite`が呼ばれる流れ

次の図は、問題のあるアイテムを再試行する場面で、リスナーが`PROPAGATION_REQUIRES_NEW`を使って記録する例です。

- **`PROPAGATION_REQUIRES_NEW`**: 既存のトランザクションとは独立した新しいトランザクションで処理を実行する、Springのトランザクション伝播設定です。呼び出し元がロールバックされても、こちらでコミットした内容は残ります。ここでは、記録を残すための回避策として使います。

```plantuml
@startuml
participant "ステップ" as Step
participant "ItemWriter" as Writer
participant "SkipListener" as Listener
database "DB" as DB

note over Step : チャンクの書き込みに失敗し、\nチャンクスキャンを実施中

Step -> DB : 単一アイテム用トランザクションを開始
Step -> Writer : 問題のあるアイテムを再試行
Writer --> Step : 例外
Step -> Listener : onSkipInWrite(item, t)

group PROPAGATION_REQUIRES_NEW（独立したトランザクション）
  Listener -> DB : 別トランザクションを開始
  Listener -> DB : スキップしたアイテムを記録
  Listener -> DB : コミット（記録は残る）
end

Listener --> Step : 戻る
Step -> DB : 単一アイテム用トランザクションをロールバック
note over Step, DB : 同じトランザクションで記録していた場合、\nその記録もここで失われる
@enduml
```

## 原因

実行時ロジックの不具合ではなく、ドキュメントの記述に問題がありました。

- **API契約の説明不足**: `SkipListener`のJavadocには「コミット直前まで呼ばれない」とあるだけで、各メソッドがどのトランザクションで呼ばれ、それがロールバックされ得るのかが書かれていませんでした。[ItemWriteListener#onWriteError](https://docs.spring.io/spring-batch/reference/api/org/springframework/batch/core/listener/ItemWriteListener.html#onWriteError(java.lang.Exception,org.springframework.batch.infrastructure.item.Chunk))や[ChunkListener#onChunkError](https://docs.spring.io/spring-batch/reference/api/org/springframework/batch/core/listener/ChunkListener.html#onChunkError(java.lang.Exception,org.springframework.batch.infrastructure.item.Chunk))には、ロールバックされようとしているトランザクション内で実行されることが明記されており、説明に差がありました。
- **リファレンスの誤解を招く記述**: 課題概要で挙げたリファレンスの保証が、実際の動作と合っていませんでした。

## 対応方針

[コミット 8561ba1ee025](https://github.com/spring-projects/spring-batch/commit/8561ba1ee02540ae79f6a18679fff7d209c35419)で、Javadocとリファレンスが修正されました。**変更はドキュメントのみで、実行時の動作は変わりません。**

| 対象 | 変更前 | 変更後 |
|---|---|---|
| `SkipListener`のJavadoc（`SkipListener.java`） | コミット直前まで呼ばれない、とだけ説明 | アイテムをスキップするか、ステップを失敗させるかが決まる直前に呼ばれる、という説明に修正<br>メソッド別のトランザクションを追記<br>`PROPAGATION_REQUIRES_NEW`の使用を推奨 |
| リファレンス（`intercepting-execution.adoc`） | 常にコミット直前に呼ばれ、リスナーの処理はロールバックされないと保証 | この保証を削除。メソッド別の説明と、リスナーの処理がコミットされるとは限らない旨のWARNINGを追加 |

`PROPAGATION_REQUIRES_NEW`の推奨は、`ChunkListener#onChunkError`や`ItemWriteListener#onWriteError`と同じ指針です。また、「適切なスキップメソッドは、アイテムごとに1回だけ呼ばれる」という保証は、リファレンスに引き続き記載されています。

### 利用者が確認すべきこと

アップグレードしただけでは、スキップ記録が失われる問題は解消しません。今回の修正は実行時の動作を変えていないため、アップグレードの予定がなくても、現在のリスナー実装を確認してください。`SkipListener`を実装している場合は、次の点を確認してください。

- リスナー内でDBへの記録など、トランザクションを伴う操作をしているか
- している場合、その操作が`PROPAGATION_REQUIRES_NEW`で実行されるか。たとえば、記録処理を別のBeanに切り出し、`@Transactional(propagation = Propagation.REQUIRES_NEW)`を付けます。別のBeanに切り出すのは、同じクラス内のメソッド呼び出しでは、Springの標準的なプロキシ方式の`@Transactional`が効かないためです。

特に`onSkipInWrite`では、呼び出し時のトランザクションが必ずロールバックされるため、優先して確認することをおすすめします。

### issue本文とdiffの齟齬

大筋は一致していますが、次の点に違いがあります。

- **ロールバックされる範囲**: issue本文は、`SkipListener`全般がチャンクスキャン時に呼ばれ、そのトランザクションがロールバックされるように読めます。一方diffでは、これに当たるのは`onSkipInWrite`だけで、`onSkipInRead`と`onSkipInProcess`の結末は残りのアイテム次第です。本要約はdiffの区別に従っています。

なお、`onSkipInRead`のJavadocには、読み込んだアイテムがバッファされない場合（読み込んだアイテムをメモリに保持せず、ロールバック後に`ItemReader`から読み直す場合）、ロールバック後の再読み込みによって同じ原因で繰り返し呼ばれるという既存の記述が残っています。このため、`onSkipInRead`で記録する場合は、同じ原因の記録が重複する可能性も考慮してください。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: issue本文とdiffからは特定できません。
- **バグが発生したコミット**: issue本文とdiffからは特定できません。

参考として、修正側の情報は次のとおりです（発生時期を示すものではありません）。

- 修正コミット: [8561ba1ee025](https://github.com/spring-projects/spring-batch/commit/8561ba1ee02540ae79f6a18679fff7d209c35419)
- マイルストーン: 6.1.0-M2
- `for: backport-to-6.0.x`ラベルが付いており、6.0.xへのバックポート対象です。実際に取り込まれたバージョンはissue本文とdiffからは確認できません。
