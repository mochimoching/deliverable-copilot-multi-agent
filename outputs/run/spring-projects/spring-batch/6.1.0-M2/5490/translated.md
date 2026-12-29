*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:57:37に生成されました）*

# ChunkOrientedStepがFaultTolerantChunkProcessorと異なり、チャンクスキャン中にItemProcessorを再呼び出ししない

**Issue番号**: #5490
**状態**: closed | **作成者**: se-meiser | **作成日**: 2026-08-11
**ラベル**: type: bug, status: for-internal-team, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5490

## 内容

**バグの説明**

Spring Batch 6.0.4では、非推奨の`TaskletStep`のコードパスと新しい`ChunkOrientedStep`のコードパスで、スキップスキャン中の動作が異なります。`TaskletStep`は`ItemProcessor`を再呼び出ししますが、`ChunkOrientedStep`は以前にキャッシュされたプロセッサーの出力を再利用します。

プロセッサーがJPAエンティティを作成する場合、これにより`ChunkOrientedStep`は、最初の書き込みが失敗してトランザクションがロールバックされた後に、古い状態の（stale）エンティティを書き込むことになります。この古い状態のエンティティは別の例外を発生させるため、
`SkipListener#onSkipInWrite`は、アイテムがスキップされる原因となったビジネス例外ではなく、後続で発生したHibernateの例外を受け取ります。

どちらの実装も6.0.4に含まれています。リンク先の再現プログラムは、同一の
リーダー、プロセッサー、ライター、エンティティ、チャンクサイズ、スキップ設定を使用して、1つのアプリケーション内で両方のジョブを実行します。異なるのはステップビルダーのAPIだけです。

**環境**

- Spring Batch: 6.0.4
- Java: 17
- Spring Framework / Spring Boot: 7.0.8 / 4.1.0
- JPAプロバイダー: Hibernate ORM 7.4.1.Final
- データベース: H2
- ビルドツール: Maven

**再現手順**

1. 生成されるidと`@Version`フィールドを持つJPAエンティティを定義します。その`@PrePersist`コールバックは、無効なエンティティに対して`BusinessValidationException`をスローします。
2. 各入力アイテムに対してこのエンティティを作成する`ItemProcessor`を設定します。
3. `EntityManager.persist`と`flush`を呼び出す`ItemWriter`と、`BusinessValidationException`をスキップするフォールトトレラントなステップを設定します。
4. 非推奨のAPIで構築したステップで、有効 / 無効 / 有効という同じ入力を実行します。

   ```java
   new StepBuilder("taskletStep", jobRepository)
           .chunk(1, transactionManager)
           .reader(reader()).processor(processor()).writer(writer())
           .faultTolerant()
           .skip(BusinessValidationException.class).skipLimit(10)
           .listener(recordingSkipListener)
           .build();
   ```

5. 新しいAPIで構築したステップで、同じ入力を実行します。

   ```java
   new StepBuilder("chunkOrientedStep", jobRepository)
           .chunk(1)
           .transactionManager(transactionManager)
           .reader(reader()).processor(processor()).writer(writer())
           .faultTolerant()
           .skip(BusinessValidationException.class).skipLimit(10)
           .listener(recordingSkipListener)
           .build();
   ```

6. `SkipListener#onSkipInWrite`が受け取るthrowableと、プロセッサーの呼び出し回数を比較します。

**期待される動作**

同じSpring Batchバージョン内では、2つのステップ実装はスキャンモードの動作を同じに保つべきです。
無効なアイテムについて、`SkipListener#onSkipInWrite`は元の`BusinessValidationException`を受け取るべきであり、スキャンモードで使用される、プロセッサーが作成したエンティティは、失敗した書き込みによって変更されたものではなく、新しいものであるべきです。

**最小限の完全な再現可能な例**

https://github.com/se-meiser/spring-batch-scan-mode-reproducer


---

### 追加の分析

#### 観測された結果

非推奨の`TaskletStep`のパスは、スキップリスナーに`BusinessValidationException`を渡します。`ChunkOrientedStep`のパスは、以下を渡します。

```text
org.hibernate.PropertyValueException: Detached entity with generated id '...' has an uninitialized version value
```

また、この再現プログラムは、非推奨のパスのスキャン中にはプロセッサーが再度呼び出されるものの、`ChunkOrientedStep`のスキャン中には呼び出されないことも示しています。

#### メカニズム

1. プロセッサーがJPAエンティティを作成します。
2. ライターが`persist`と`flush`を呼び出します。Hibernateは、`@PrePersist`コールバックがビジネス例外をスローする前に、生成されたidをJavaのエンティティインスタンスに割り当てます。
3. チャンクのトランザクションはロールバックされますが、ロールバックしてもそのJavaインスタンスに割り当てられたidは解除されません。インスタンスは、nullでないidとnullの`@Version`を持つ状態になります。
4. `ChunkOrientedStep#writeChunk`が、処理済みの出力を`chunkTracker.enterScanMode(chunk)`で保存します。
5. 続くトランザクションで、`ChunkOrientedStep#scan`は、キャッシュされた出力に対して`itemWriter.write(singleItemChunk)`を直接呼び出します。そのため、Hibernateは古い状態の/デタッチされたエンティティを検出し、`PropertyValueException`をスローします。
6. そのスキャンモードの例外が`SkipListener#onSkipInWrite`に渡され、元の検証エラーが隠されてしまいます。

以前の`FaultTolerantChunkProcessor#transform`は、`processorTransactional`がfalseでない限り、入力を再処理していました。

```java
O cached = (cacheIterator != null && cacheIterator.hasNext()) ? cacheIterator.next() : null;
if (cached != null && !processorTransactional) {
    output = cached;
} else {
    output = doProcess(item);
}
```

`processorTransactional`のデフォルトは`true`でした。6.0.4の`ChunkOrientedStepBuilder`には、対応するオプションがありません。

#### すでに修正済みの関連課題

これは、6.0.4にすでに含まれている以下の修正とは別の問題です。

- [#5210](https://github.com/spring-projects/spring-batch/issues/5210) — スキャン前のトランザクションのロールバック / 永続化コンテキストのクリーンアップ。ここでの古い状態は、処理済みの出力として保持されているJavaオブジェクト上にあり、永続化コンテキストをクリアしても元に戻すことはできません。
- [#5377](https://github.com/spring-projects/spring-batch/issues/5377) — `UnexpectedRollbackException`を引き起こしていたJPAのスキップ処理。今回のケースでは、アイテムはスキップされますが、報告される理由が誤っています。

関連する背景: [#3950](https://github.com/spring-projects/spring-batch/issues/3950) では、書き直しの目標が「現在の動作への変更を最小限にすること」と述べられていました。Spring Batch 6の移行ガイドには、ビルダーの構文変更は記載されていますが、このスキャンモードの動作変更や`processorTransactional`の代替手段については記載されていません。

#### 影響

失敗した書き込みによって変更される出力を生成するプロセッサーであれば、どれでも誤解を招くスキップ理由が報告される可能性があります。JPAエンティティは分かりやすい例ですが、変更された要件の範囲はより広く、処理済みの出力は、単に再処理可能であるだけでなく、トランザクションの失敗後に安全に再書き込みできなければならなくなっています。

#### 考えられる方向性

1. スキャン対象のアイテムに対して`ItemProcessor`を再呼び出しし、以前のデフォルトの動作を復元する。
2. `processorTransactional`に相当する明示的なオプションを`ChunkOrientedStepBuilder`に再導入する。
3. キャッシュされた出力の再利用が意図的なものであれば、この移行時の動作をドキュメントに記載し、`SkipListener#onSkipInWrite`のために元の書き込み例外を保持することを検討する。この例外は、`onWriteError`が呼び出される時点で`ChunkOrientedStep#writeChunk`において利用可能です。

望ましい方向性を示していただければ、喜んでPRを提出します。


## コメント

### コメント 1 by fmbenhassine (2026-08-25)

これは妥当な課題です。ご報告と、サンプルのご提供をありがとうございます！

スキャン対象のアイテムに対して`ItemProcessor`を再呼び出しするという以前のデフォルトの動作を復元し、新しい実装に`processorTransactional`フラグを再導入します。
