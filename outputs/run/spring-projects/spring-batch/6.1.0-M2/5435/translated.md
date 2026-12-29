*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 01:51:33に生成されました）*

# MongoDB永続化モデルクラスおよびリソースに対するGraalVMランタイムヒントの欠落

**Issue番号**: #5435
**状態**: closed | **作成者**: joshlong | **作成日**: 2026-06-21
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5435

## 内容

こんにちは。新しいBoot 4.1 + MongoDBの構成で、GraalVMネイティブイメージのコンパイルが失敗します。

次のように`RuntimeHintsRegistrar`を作成すると、動作するようです。

```
    static class Hints implements RuntimeHintsRegistrar {

        @Override
        public void registerHints(@NonNull RuntimeHints hints, @Nullable ClassLoader classLoader) {
            for (var c : new Class[]{
                    org.springframework.batch.core.repository.persistence.JobInstance.class,
                    org.springframework.batch.core.repository.persistence.ExecutionContext.class,
                    org.springframework.batch.core.repository.persistence.ExitStatus.class,
                    org.springframework.batch.core.repository.persistence.StepExecution.class,
                    org.springframework.batch.core.repository.persistence.JobExecution.class,
                    org.springframework.batch.core.repository.persistence.JobParameter.class,
            }) {
                hints.reflection().registerType(c, MemberCategory.values());
            }

            var prefix = "org/springframework/batch/core/";
            for (var r : new String[]{
                    "schema-mongodb", //
                    "schema-drop-mongodb"}) {
                for (var suffix : "jsonl,js".split(",")) {
                    var path = prefix + r + "." + suffix;
                    var resource = new ClassPathResource(path);
                    if (resource.exists()) {
                        hints.resources().registerResource(resource);
                    }
                }
            }
        }
    }
```

## コメント

### コメント 1 by DragonFSKY (2026-06-23)

ご報告ありがとうございます。コミュニティからのコントリビューションに適しているとお考えであれば、私が取り組んでみたいと思います。

現在の案は、変更を`CoreRuntimeHints`に限定するものです。具体的には、この課題で言及されているMongoDBスキーマリソース（`schema-mongodb`と`schema-drop-mongodb`、それぞれ`jsonl`と`js`の両方）を登録し、そこに挙げられているMongoDB永続化モデルクラスのリフレクションヒントを追加します。

また、それらのリソースがクラスパス上で利用可能であること、および対応するランタイムヒントが登録されていることを検証する、対象を絞った回帰テストも追加するつもりです。

### コメント 2 by DragonFSKY (2026-06-23)

上記で説明した、対象を絞った変更を含む [#5441](https://github.com/spring-projects/spring-batch/issues/5441) を作成しました。
