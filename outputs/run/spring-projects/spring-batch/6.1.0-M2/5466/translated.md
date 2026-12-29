*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:39:12に生成されました）*

# アイテムハンドラーがリスナーアノテーションも持つ場合、インターフェースのリスナーコールバックが2回呼び出される

**Issue番号**: #5466
**状態**: closed | **作成者**: benelog | **作成日**: 2026-07-22
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5466

## 内容

**バグの説明**

`ItemReader`、`ItemProcessor`、または`ItemWriter`が`StepListener`のサブインターフェース（例: `ItemProcessListener`）を実装し、さらにリスナーアノテーション（例: `@BeforeStep`）が付与されたメソッドも持つ場合、そのオブジェクトはリスナーとして2回登録されるため、すべてのインターフェースコールバックがアイテムごとに2回発火します。アノテーションが付与されたメソッド自体は1回だけ発火し、二重になるのはインターフェースコールバックのみです。

`ChunkOrientedStepBuilder#addAsStreamAndListener`には、排他的でない2つの分岐があります。`instanceof StepListener`は生のオブジェクトを追加し、`StepListenerFactoryBean.isListener(...)`はプロキシを追加します。`AbstractListenerFactoryBean#getObject`は**アノテーションだけでなくインターフェースによっても**コールバックを解決するため、プロキシは同じインターフェースコールバックを同じターゲットに委譲します。

これは5.2.xからのリグレッションです。5.2.xでは`SimpleStepBuilder#registerAsStreamsAndListeners`が単一の`StepListenerFactoryBean.isListener(...)`分岐を使用していたため、オブジェクトは1回だけ登録されていました。この問題は通知なく発生します。状態（カウンター、ファイル）を蓄積するリスナーは二重になった結果を生成しますが、ジョブは正常に完了します。

**環境**

Spring Batch 6.0.4（Spring Boot 4.1.0）、Java 17+、データベースなし。`main`にも依然として存在します。

**再現手順**

以下の再現コードを実行します（`./gradlew bootRun`）。2つの同一のジョブが実行されます。一方のプロセッサーは`ItemProcessListener`のみを実装し、もう一方は同じプロセッサーに`@BeforeStep`メソッドを1つ加えたものです。

```text
without a listener annotation = [beforeProcess:1, afterProcess:1, beforeProcess:2, afterProcess:2]
with @BeforeStep added        = [beforeStep, beforeProcess:1, beforeProcess:1, afterProcess:1, afterProcess:1, beforeProcess:2, beforeProcess:2, afterProcess:2, afterProcess:2]
```

`./gradlew test`も同じことを検証します。`callbacksFireOnceWhenOnlyTheInterfaceIsImplemented`は成功し、`callbacksShouldAlsoFireOnceWhenAListenerAnnotationIsAdded`は失敗します。

**期待される動作**

アノテーションが付与されたリスナーメソッドを追加しても、インターフェースコールバックの呼び出され方が変わってはなりません。

```text
with @BeforeStep added        = [beforeStep, beforeProcess:1, afterProcess:1, beforeProcess:2, afterProcess:2]
```

**最小限の完全な再現可能サンプル**

https://github.com/benelog/spring-batch-practice/tree/main/issue-duplicate-listener

**修正案**

5.2.xと同様に、2つの分岐を相互排他的にします。`StepListenerFactoryBean.isListener`はインターフェースのみの実装に対してもすでに`true`を返すため、ファクトリーの分岐で両方のケースをカバーできます。

```java
if (StepListenerFactoryBean.isListener(itemHandler)) {
    this.stepListeners.add(StepListenerFactoryBean.getListener(itemHandler));
}
else if (itemHandler instanceof StepListener listener) {
    this.stepListeners.add(listener);
}
```

**関連**

- [#5451](https://github.com/spring-projects/spring-batch/issues/5451) — `@BeforeStep`/`@AfterStep`が`ChunkOrientedStepBuilder#listener(Object)`で無視される: 異なるコードパスですが、同じクラスです。
- [#2077](https://github.com/spring-projects/spring-batch/issues/2077) (BATCH-1493) — 手動登録による、同じ「2回登録され、2回呼び出される」症状。2.xで修正済みです。


## コメント

### コメント 1 by n-dlms (2026-08-04)

この課題を調査しました。根本原因は`ChunkOrientedStepBuilder#addAsStreamAndListener`にあります。`instanceof StepListener`の分岐と`StepListenerFactoryBean.isListener`の分岐が相互排他的になっていません。アノテーションが存在する場合、`StepListenerFactoryBean.getListener`はプロキシ（生のオブジェクトとは異なるインスタンス）を返すため、生のオブジェクトとプロキシの両方が登録され、インターフェースコールバックが2回発火します。

分岐を相互排他的にする修正（ファクトリーの分岐を先に評価し、`instanceof StepListener`にフォールバックする）を用意し、`ChunkOrientedStepTests`に2つのリグレッションテストを追加しました。まもなくPRを作成します。
