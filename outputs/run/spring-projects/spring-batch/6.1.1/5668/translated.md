*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:43:02に生成されました）*

# 「Unit Testing」の章タイトルが内容と一致していない

**Issue番号**: #5668
**状態**: closed | **作成者**: benelog | **作成日**: 2026-11-16
**ラベル**: in: documentation, type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5668

## 内容

[Unit Testing](https://docs.spring.io/spring-batch/reference/testing.html)の章は「Unit Testing」というタイトルですが、その大部分は、ジョブの`ApplicationContext`をロードしてジョブまたはステップを実行するテストについてのものです。章の導入部自体が次のように述べています。「Springコアのドキュメントでは、Springを使った単体テストと統合テストの方法が非常に詳しく説明されているため、ここでは繰り返しません。しかし、バッチジョブを『エンドツーエンド』でテストする方法を考えることは重要であり、それがこの章で扱う内容です。」5つのセクションのうち、`new`でオブジェクトを生成し、Springを使用しないテストを示しているのは「Mocking Domain Objects」だけです。

Spring Frameworkのリファレンスでは、線引きが異なります。[Unit Testing](https://docs.spring.io/spring-framework/reference/testing/unit.html)セクションでは、「Springやその他のコンテナを使わずに、`new`演算子を使用してインスタンス化されたオブジェクトによる」テストを説明しており、Spring TestContext Frameworkを通じて`ApplicationContext`をロードするテストは[Integration Testing](https://docs.spring.io/spring-framework/reference/testing/integration.html)で扱われています。Spring Batchのユーザーは両方のリファレンスを読むため、同じ用語が異なる範囲を指していると混乱を招きます。たとえば、「Creating a Unit Test Class」に従った読者は、最終的にジョブ設定全体をロードするテストを作成することになりますが、これはSpring Frameworkのリファレンスでは統合テストと呼ばれるものです。

Spring Batchのドキュメント内でも、この点は一貫していません。ページのファイルは`testing.adoc`、アンカーは`testing`であり、[インデックスページ](https://docs.spring.io/spring-batch/reference/index.html)からは「Unit and Integration Testing」としてリンクされていますが、ページタイトルとナビゲーションでは「Unit Testing」となっています。

私の推測では、このタイトルは、JUnitで書かれたテストをすべて単体テストと呼ぶことに由来しています。この章は1.xのリファレンス以来「Unit Testing」というタイトルであり、当時のEnd To End Testingセクションでは、`fixedLengthImportJob`を実行してデータベースを確認するテストを「the following unit test code」（以下の単体テストコード）として紹介していました。現在でも、「Creating a Unit Test Class」でセットアップするクラスの名前は`SkipSampleFunctionalTests`のままです。

## 変更案

`spring-batch-docs/modules/ROOT/pages/testing.adoc`において：

- 章タイトル`= Unit Testing`：ファイル名およびアンカーと一致する`= Testing`、またはインデックスページと一致する`= Unit and Integration Testing`のいずれかにします。私はどちらでも構いません。
- セクションタイトル`== Creating a Unit Test Class` → `== Creating a Test Class`。既存のリンクが引き続き機能するように、`creatingUnitTestClass`アンカーは維持します。
- 「For the unit test to run a batch job, the framework must load the job's `ApplicationContext`.」 → 「For a test to run a batch job, the framework must load the job's `ApplicationContext`.」

その他の「unit test」の出現箇所はそのままで問題ありません。導入部ではこの用語を一般的な意味で使用しており、「Mocking Domain Objects」ではSpring Frameworkの意味での単体テストを示しています。

上記のテキストは6.0.6と`main`で同じです。これらの変更を含むPRを作成する予定です。


## コメント

### コメント 1 by benelog (2026-11-16)

@fmbenhassine この件について#5669を作成しました。ナビゲーションに表示される章タイトルが変わるため、6.0.xのパッチリリースよりも、Spring Batch 6.1または7.0で行うのがよいと思います。ファイルはすでに`testing.adoc`なのでページのURLは変わらず、PRでは`creatingUnitTestClass`アンカーを維持しています。新しいセクションタイトルに合わせてこのアンカーの名前も変更したい場合は、セクションのURLが変わることになり、それも新しいバージョンで行うべき理由の一つになります。PRでは章タイトルに`= Testing`を使用していますが、ご希望であれば`= Unit and Integration Testing`に切り替えることもできます。


### コメント 2 by fmbenhassine (2026-12-09)

この件を提起していただきありがとうございます。アンカーがパッチリリースで更新されても問題ありません。これは6.1.1で予定しました。
