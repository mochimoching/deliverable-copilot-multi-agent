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

- **チャンクスキャン**: チャンクの書き込みに失敗したとき、アイテムを1件ずつ個別のトランザクションで再試行し、問題のあるアイテムを特定する処理です。
- **`PROPAGATION_REQUIRES_NEW`**: 既存のトランザクションとは独立した新しいトランザクションで処理を実行する、Springのトランザクション伝播設定です。呼び出し元がロールバックされても、こちらでコミットした内容は残ります。

### `onSkipInWrite`が呼ばれる流れ

次の図は、問題のあるアイテムを再試行する場面で、リスナーが`PROPAGATION_REQUIRES_NEW`を使って記録する例です。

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
- **リファレンスの誤解を招く記述**: コミット直前の呼び出しを保証し、リスナーの処理はロールバックされないと読める内容になっていました。

## 対応方針

[コミット 8561ba1ee025](https://github.com/spring-projects/spring-batch/commit/8561ba1ee02540ae79f6a18679fff7d209c35419)で、Javadocとリファレンスが修正されました。**変更はドキュメントのみで、実行時の動作は変わりません。**

| 対象 | 変更前 | 変更後 |
|---|---|---|
| `SkipListener`のJavadoc（`SkipListener.java`） | コミット直前まで呼ばれない、とだけ説明 | アイテムの結末（スキップまたはステップ失敗）が決まる直前まで呼ばれない、と修正。3メソッドそれぞれに呼び出し時のトランザクションを追記し、`PROPAGATION_REQUIRES_NEW`の使用を推奨 |
| リファレンス（`intercepting-execution.adoc`） | 常にコミット直前に呼ばれ、リスナーの処理はロールバックされないと保証 | この保証を削除。メソッド別の説明と、リスナーの処理がコミットされるとは限らない旨のWARNINGを追加 |

`PROPAGATION_REQUIRES_NEW`の推奨は、`ChunkListener#onChunkError`や`ItemWriteListener#onWriteError`と同じ指針です。また、「適切なスキップメソッドは、アイテムごとに1回だけ呼ばれる」という保証は、リファレンスに引き続き記載されています。

### 利用者が確認すべきこと

アップグレードしただけでは、スキップ記録が失われる問題は解消しません。`SkipListener`を実装している場合は、次の点を確認してください。

- リスナー内でDBへの記録など、トランザクションを伴う操作をしているか
- している場合、その操作が`PROPAGATION_REQUIRES_NEW`で実行されるか（例: 記録処理を別のBeanに切り出し、`@Transactional(propagation = Propagation.REQUIRES_NEW)`を付ける）

特に`onSkipInWrite`では、呼び出し時のトランザクションが必ずロールバックされるため、優先して確認することをおすすめします。

### issue本文とdiffの齟齬

大筋は一致していますが、次の2点に違いがあります。

- **ロールバックされる範囲**: issue本文は、`SkipListener`全般がチャンクスキャン時に呼ばれ、そのトランザクションがロールバックされるように読めます。一方diffでは、これに当たるのは`onSkipInWrite`だけで、`onSkipInRead`と`onSkipInProcess`の結末は残りのアイテム次第です。本要約はdiffの区別に従っています。
- **表現の強さ**: issue本文は別のトランザクションを使用する「必要がある」としていますが、diffでは「使うべき（should）」という推奨の表現です。

なお、`onSkipInRead`のJavadocには、読み込んだアイテムがバッファされない場合、ロールバック後の再読み込みによって同じ原因で繰り返し呼ばれるという既存の記述が残っています。リファレンスの「1回だけ」という保証との関係は、issue本文とdiffでは説明されていません。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: issue本文とdiffからは特定できません。
- **バグが発生したコミット**: issue本文とdiffからは特定できません。

参考として、修正側の情報は次のとおりです（発生時期を示すものではありません）。

- 修正コミット: [8561ba1ee025](https://github.com/spring-projects/spring-batch/commit/8561ba1ee02540ae79f6a18679fff7d209c35419)
- マイルストーン: 6.1.0-M2
- `for: backport-to-6.0.x`ラベルが付いており、6.0.xへのバックポート対象です。実際に取り込まれたバージョンは入力からは確認できません。
