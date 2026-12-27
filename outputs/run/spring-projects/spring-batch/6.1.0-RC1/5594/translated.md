*（このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.6)によって2026年12月27日 19:20:59に生成されました）*

# チャンクトランザクションがコミットされない場合にChunkOrientedStepがステップ実行を復元しない

**Issue番号**: #5594
**状態**: closed | **作成者**: AndreaBosmanWork | **作成日**: 2026-10-13
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5594

## 内容

**バグの説明**

`ChunkOrientedStep`では、チャンク処理とメタデータ更新が成功した後にトランザクション同期が`beforeCommit`から例外をスローすると、ロールバックが確認されているにもかかわらず、ジョブが`UNKNOWN`になり、再起動できなくなります。互換性用のチャンクエンジンでは、同じセットアップで`FAILED`が記録され、正常に再起動できます。

**環境**

- Spring Batch 6.0.5、Spring Framework 7.0.9、Java 17
- PostgreSQL 17.11、PostgreSQL JDBC 42.7.13、Testcontainers 2.0.5
- JDBCの`JobRepository`と業務データの書き込みは、`DataSource`と`DataSourceTransactionManager`を共有しています
- デフォルトのBatch実行コンテキストシリアライザーを使用し、アプリケーションコードやカスタムシリアライザーはありません

追加のフレームワーク回帰テストでも、upstreamのmainの`de91ffcaccf887c32f86b683d9430ff2329e4818`（6.1.0-SNAPSHOT）で失敗が再現します。

**再現手順**

1. チャンクサイズ1で、3件のデータベースレコードを処理します。
2. 1件目のレコードを正常にコミットします。
3. 2回目の書き込みで、`beforeCommit`が`IllegalStateException`をスローする`TransactionSynchronization`を登録します。
4. `afterCompletion`で`STATUS_ROLLED_BACK`であること、および1件目のレコードの業務データ更新だけがコミットされたままであることを検証します。
5. `FAILED`ステータスであることを確認し、同じジョブインスタンスを再起動して2件目と3件目のレコードを処理します。

パラメータ化テストでは、`chunk(1, transactionManager)`と`chunk(1).transactionManager(transactionManager)`を比較します。互換性用の方は成功し、ネイティブの方は`expected FAILED but was UNKNOWN`で失敗します。

**期待される動作**

ロールバックが確認され、メタデータストレージが利用可能であれば、ジョブは`FAILED`になり、最後にコミットされたチェックポイントから再起動できます。この失敗は物理コミットの前に発生し、ロールバックという確定した結果が観測されます。

**実際の動作**

`StepExecution`のバージョンは、メモリ上では3に進みます。ロールバックによりデータベースのバージョンは2に戻りますが、メモリ上は3のままです。最後のメタデータ保存が失敗します。

```text
org.springframework.dao.OptimisticLockingFailureException:
Attempt to update step execution id=1 with wrong version (3), where current version is 2
```

ジョブは`UNKNOWN`になり、通常の再起動はブロックされます。

**最小限の完全な再現サンプル**

[スタンドアロンのMaven/PostgreSQL再現プログラム](https://github.com/AndreaBosmanWork/spring-batch/tree/reproduce/chunk-rollback/spring-batch-rollback-reproducer)。

Java 17以上とDockerを使用して、次を実行します。

```sh
git clone --depth 1 --branch reproduce/chunk-rollback https://github.com/AndreaBosmanWork/spring-batch.git
cd spring-batch
./mvnw -B -f spring-batch-rollback-reproducer/pom.xml test
```

2回の呼び出しが行われ、互換性用の方は成功し、ネイティブの方はステータスのアサーションで失敗するはずです。このブランチは、リリース済みでパッチを適用していない6.0.5の依存関係を使用しています。

**修正案**

別の[修正ブランチ](https://github.com/AndreaBosmanWork/spring-batch/tree/fix/chunk-rollback-metadata)にある修正候補は、`TaskletStep`のトランザクション完了時のリカバリーに倣っています。メタデータの更新が開始されていた場合は、ロールバックが確認された後にメタデータのスナップショットを復元し、読み取り件数とスキップ件数を保持し、トランザクションの結果が不明な場合は再起動を明示的にブロックします。

新しいテストは、逐次処理と並行処理、保存されたリーダーとライターのコンテキスト、`beforeCommit`とストリーム更新の失敗、コミット済みのカウンター、再起動、およびコミット結果が不確定な場合を対象としています。upstreamの8モジュールすべてのMaven検証は成功し、3,045件のテストが実行され、失敗とエラーは0件、既存のテストスイートが報告するスキップされたテストは130件です。分離したPostgreSQL/H2での検証と、6.0.5とmainの両方に対する焦点を絞ったチェックも、この修正候補で成功します。

**関連する経緯**

[#5199](https://github.com/spring-projects/spring-batch/issues/5199)と[#5182](https://github.com/spring-projects/spring-batch/issues/5182)は6.0.2で解決されており、それらの修正は6.0.5に含まれています。今回の再現手順で発生するのは、処理が成功した後の、メタデータ更新中またはトランザクション完了中における、より後の段階の失敗です。


## コメント

### コメント 1 by fmbenhassine (2026-10-16)

これは正当な課題です。報告していただき、また例を提供していただき、ありがとうございます！

この問題は「beforeCommit」での例外にとどまらない広範なものであるため、それに合わせてタイトルを編集しました。
