*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:46:43に生成されました。*

# LateBindingAutowireCandidateResolverが子ジョブのアプリケーションコンテキストのBeanを解決できない

## 課題概要

ジョブごとに子アプリケーションコンテキストを分けている構成で、Spring Batch を 6.0.6 から 6.1.0 に上げると、子コンテキスト内の Bean の依存性注入が失敗するという課題です（[#5677](https://github.com/spring-projects/spring-batch/issues/5677)）。

報告された構成では、親コンテキストが Spring Batch のインフラストラクチャを持ち、`AutomaticJobRegistrar`（子コンテキストを作り、その中のジョブを `JobRegistry` に登録するクラス）と `GenericApplicationContextFactory`（設定クラスから子コンテキストを作るクラス）が各ジョブの設定を専用の子コンテキストにロードします。子コンテキストで定義したステップスコープの `ItemReader`（Bean 名 `reader`）を、同じ子コンテキストの `Step` に注入しようとすると、次のエラーになります。

```
org.springframework.beans.factory.NoSuchBeanDefinitionException:
No bean named 'reader' available
```

失敗するのはジョブの実行中ではなく、アプリケーションコンテキストの初期化時です。

本来は、子コンテキストで定義した Bean は、その子コンテキストの中で見つかるべきです。

**用語の補足**

- **親子アプリケーションコンテキスト**: コンテキストを階層化する Spring の仕組みです。子からは親の Bean を参照できますが、親から子の Bean は参照できません。
- **モジュラージョブ設定**: `@EnableBatchProcessing(modular = true)` などを使い、ジョブごとに設定を別々の子コンテキストへ分離する方式です。現在は非推奨です。

**アップグレード時の確認ポイント**

`AutomaticJobRegistrar` や `GenericApplicationContextFactory` を使ってジョブごとに子コンテキストを作っている場合は、この問題に該当する可能性があります。該当する構成では 6.1.0 を避け、修正の対象マイルストーンである 6.1.1 以降へ上げてください。失敗はジョブの実行中ではなくコンテキストの初期化時に起きるため、検証環境で 6.1.0 のアプリケーションを起動すれば、該当するかどうかを確認できます。

報告された原因は、子コンテキストの Bean をルート側（親コンテキスト側）で探してしまうことです。そのため、コンテキストが1つだけの構成では同じ失敗は起きにくいと考えられます（推測。issue に明記はありません）。

## 原因

報告者は、`@JobParameter` のサポートのために導入された `LateBindingAutowireCandidateResolver` が関係していると分析しています。

このクラスは、別の `AutowireCandidateResolver` を委譲先（`delegate`）として内部に持つラッパーです。`AutowireCandidateResolver` は、注入先に対して、どの Bean や値が候補になるかを判定する Spring Framework のインターフェースです。diff によると、修正前は `BeanFactoryAware`（自分が属する `BeanFactory` を受け取るためのインターフェース）を実装しておらず、受け取った `BeanFactory` を委譲先へ渡す処理がありませんでした。

報告者の分析では、このために次の流れで失敗したと見られます。

1. 委譲先が、子コンテキストではなくルートの `BeanFactory`（この構成では親コンテキストの `BeanFactory`）に関連付けられたままになる
2. 候補の解決中に行われる Bean の検索が、ルートコンテキストに対して実行される
3. `reader` は子コンテキストにしかないため、見つからずに例外となる

次の図は、報告者の分析と diff をもとに、修正前後の検索先の違いを簡略化したものです。実際の内部呼び出しを厳密に示すものではありません。

```plantuml
@startuml
participant "子の BeanFactory" as Child
participant "LateBindingAutowire\nCandidateResolver" as Resolver
participant "委譲先の\nAutowireCandidateResolver" as Delegate
participant "ルートの BeanFactory" as Root

== 修正前（6.1.0） ==
note over Delegate : ルートの BeanFactory に\n関連付けられたまま
Child -> Resolver : 注入候補の解決
Resolver -> Delegate : 委譲
Delegate -> Root : reader を検索
Root --> Delegate : 見つからない
Delegate --> Child : NoSuchBeanDefinitionException

== 修正後 ==
Child -> Resolver : setBeanFactory(子の BeanFactory)
Resolver -> Delegate : setBeanFactory(子の BeanFactory)
Child -> Resolver : 注入候補の解決
Resolver -> Delegate : 委譲
Delegate -> Child : reader を検索
Child --> Delegate : reader が見つかる
@enduml
```

## 対応方針

[PR [#5679](https://github.com/spring-projects/spring-batch/issues/5679)](https://github.com/spring-projects/spring-batch/pull/5679) で、委譲先にも正しい `BeanFactory` が伝わるように修正されています。この issue のマイルストーンは 6.1.1 です。

**本体の変更**

- `LateBindingAutowireCandidateResolver` が `BeanFactoryAware` を実装するようになりました。
- 追加された `setBeanFactory` メソッドは、委譲先も `BeanFactoryAware` を実装していれば、受け取った `BeanFactory` をそのまま渡します。

```java
@Override
public void setBeanFactory(BeanFactory beanFactory) {
	if (this.delegate instanceof BeanFactoryAware beanFactoryAware) {
		beanFactoryAware.setBeanFactory(beanFactory);
	}
}
```

これにより、委譲先による Bean の検索が、子コンテキスト自身の `BeanFactory` に対して行われるようになります。

利用者側でジョブ定義を書き換える必要はなさそうです。diff で変わったのは、テストを除くと内部クラスの `LateBindingAutowireCandidateResolver` だけで、公開 API は変わっていません。

**追加されたテスト**

`JobParameterInjectionTests` に `testChildContextsResolveTheirOwnStepScopedReaders` が追加されました。同じ設定クラスから2つの子コンテキストを作り、次の点を確認しています。

- 2つの子コンテキストが、それぞれ別の `reader` を持つ
- 注入された `reader` が、自分のコンテキストの Bean と同一である
- `@JobParameter("item")` の値が、子コンテキストごとに `first`、`second` と正しく解決される

追加テストは `modular = true` と `AutomaticJobRegistrar` を使っておらず、issue の再現手順そのものではありません。該当する構成の場合は、6.1.1 で自分のアプリケーションが起動することも確認してください。

## バグの発生タイミング

- **バグの発生した Spring Batch のバージョン**: 6.1.0（動作が確認されている最後のバージョンは 6.0.6）
- **バグが発生したコミット**: issue 本文と diff に記載がなく、特定できないため、リンクは掲載していません。`LateBindingAutowireCandidateResolver` は Javadoc に `@since 6.1` とあり、このクラスを導入した変更で混入した可能性があります（推測）。
