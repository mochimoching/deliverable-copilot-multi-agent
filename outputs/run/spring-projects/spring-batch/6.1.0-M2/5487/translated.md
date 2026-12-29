*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:55:18に生成されました）*

# パターンによるリソース指定をサポートするResourcesItemReaderのビルダーを追加

**Issue番号**: #5487
**状態**: closed | **作成者**: benelog | **作成日**: 2026-08-09
**ラベル**: in: infrastructure, type: feature
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5487

## 内容

**期待される動作**

`org.springframework.batch.infrastructure.item.file.builder`パッケージの他のリーダーやライターと一貫性があり、ファイルパターンによるリソースの指定もサポートする、`ResourcesItemReader`のビルダー：

```java
ResourcesItemReader reader = new ResourcesItemReaderBuilder()
    .filesPattern("/data/inputs/*.csv")
    .name("resourcesReader")
    .build();
```

**現在の動作**

`ResourcesItemReader`は、`org.springframework.batch.infrastructure.item.file`パッケージの中で唯一ビルダーを持たないリーダーです。デフォルトコンストラクタと`setResources(Resource[])`を通じてのみ設定できます。

Javadocではパターンを使って設定することが提案されてさえおり（"Hint: use a pattern to configure."（ヒント：設定にはパターンを使用してください））、XML設定では`ResourceArrayPropertyEditor`のおかげで、これは特別な設定なしに機能していました。しかしJava設定では、パターンの解決はユーザーに委ねられています：

```java
var resourcePatternResolver = new PathMatchingResourcePatternResolver();
ResourcesItemReader reader = new ResourcesItemReader();
reader.setResources(resourcePatternResolver.getResources("file:/data/inputs/*.csv"));
reader.setName("resourcesReader");
```

**コンテキスト**

これは、`MultiResourceItemReaderBuilder`に対して同じパターンのサポートを提案している [#5056](https://github.com/spring-projects/spring-batch/issues/5056) と対になるものです（PR [#5071](https://github.com/spring-projects/spring-batch/issues/5071)）。提案する`filesPattern(String)`メソッドは同じ命名とセマンティクスに従うため、2つのビルダーの一貫性が保たれます。

これに対するプルリクエストを間もなく提出します。


## コメント

### コメント 1 by benelog (2026-08-09)

これに対するプルリクエストを提出しました： [#5488](https://github.com/spring-projects/spring-batch/issues/5488)

### コメント 2 by fmbenhassine (2026-09-16)

この機能リクエストをありがとうございます。変更には同意しますが、 [#5056](https://github.com/spring-projects/spring-batch/issues/5056) と同様に、ビルダーメソッドはリソースの種類に依存しないままにし、プレフィックスの選択はユーザーに委ねたいと考えています。

### コメント 3 by fmbenhassine (2026-09-16)

[#5488](https://github.com/spring-projects/spring-batch/issues/5488) で解決し、930ef884df5362563b1db39353f5f9c7d1057997 で改良しました。
