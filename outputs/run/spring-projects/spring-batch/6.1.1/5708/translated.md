*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 12:04:35に生成されました）*

# MongoItemWriterのドキュメントにMongoTransactionManager使用時のトランザクション動作が記載されていない

**Issue番号**: #5708
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-12-10
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5708

## 内容

`MongoItemWriter`のJavadocには、次のように記載されています。

> MongoDBはトランザクショナルなストアではないため、書き込みデータを最後の瞬間に永続化するようベストエフォートで対応しつつ、ジョブステータスの契約も遵守します。書き込み中にエラーが発生した場合、ロールバックは試行されません。

この記述は、レプリカセットでのマルチドキュメントトランザクションをサポートするMongoDB 4.0以降(シャードクラスターでは4.2以降)、正確ではなくなっています。ステップが`MongoTransactionManager`を使用する場合、`MongoItemWriter`の書き込みはチャンクのトランザクションの一部となり、そのトランザクションとともにロールバックされます。デフォルトの`ResourcelessTransactionManager`を含む、その他のトランザクションマネージャーを使用する場合は、この記述は依然として正しいです。

また、このJavadocには、トランザクションがアクティブな場合、アイテムはバッファリングされ、`beforeCommit`の同期処理(synchronization)で書き込まれることも記載されていません。その結果、書き込みエラーはライターの呼び出しの外側で、コミット時にスローされるため、ステップのスキップポリシーとリトライポリシーは適用されません。

リファレンスドキュメントにも、関連する不正確な記述があります。付録のアイテムライターの表には、アイテムは「`MongoOperations.save(Object)`メソッドを通じて」書き込まれると記載されていますが、実際にはこのライターはバルク操作(モードに応じて`insert`、upsertを指定した`replaceOne`、または`remove`)を使用します。
