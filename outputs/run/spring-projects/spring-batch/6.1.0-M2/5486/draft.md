## 課題概要

一度もオープンされていない `JpaCursorItemReader` に対して `close()` を呼び出すと、内部で `NullPointerException` が発生し、`ItemStreamException: Error while closing item reader` としてスローされるバグです（[#5486](https://github.com/spring-projects/spring-batch/issues/5486)）。

`JpaCursorItemReader` のようなリーダーは、`open()` でリソースを確保し、`close()` で解放します。通常はステップの実行に伴ってこの順に呼ばれますが、リーダーをシングルトンBeanとして定義している場合は、**ステップが実行されなくても `close()` だけが呼ばれる**ことがあります。

> **補足: destroyメソッドの推論**
> Springコンテナは、Beanが `close()` などのメソッドを持っていると、それを破棄用のメソッドと推論し、`ApplicationContext` のシャットダウン時に自動で呼び出します。開発者が `close()` を呼ぶコードを書いていなくても動く仕組みです。

### 影響を受けやすいアプリケーション

多数のジョブ／ステップをBeanとして定義し、1回の起動で1つのジョブだけを実行するアプリケーション（CLI駆動のバッチでよくある構成）で発生します。たとえば `productJob` と `customerJob` を定義して `customerJob` だけを実行すると、使われなかった `productJob` 側のリーダーもシャットダウン時にクローズされ、次の警告ログが出ます。

```
WARN --- [           main] o.s.b.f.support.DisposableBeanAdapter    : Custom destroy method 'close' on bean with name 'productReader' propagated an exception: org.springframework.batch.infrastructure.item.ItemStreamException: Error while closing item reader
```

ログに出るのは「実行していないジョブのリーダー」のBean名なので、実行したジョブの異常と取り違えないよう注意が必要です。なお、ジョブの処理結果への影響については、issueに記載がありません。

### 発生の流れ

```plantuml
@startuml
participant "Springコンテナ\n(DisposableBeanAdapter)" as Container
participant "AbstractItemCounting\nItemStreamItemReader" as Base
participant "JpaCursorItemReader" as Reader

note over Reader
  ステップが実行されず open() が未呼び出し
  → entityManager は null のまま
end note

Container -> Base : close()（シャットダウン時）
activate Base
Base -> Reader : doClose()
activate Reader
Reader -> Reader : this.entityManager.close()
Reader --> Base : NullPointerException
deactivate Reader
Base --> Container : ItemStreamException に再ラップ
deactivate Base
Container -> Container : WARNログを出力
@enduml
```

期待される動作は、未オープンのリーダーに対する `close()` が、6.0より前と同様に何も行わない（no-op）ことです。

## 原因

`JpaCursorItemReader#doClose()` が、`entityManager` のnullチェックをせずに `this.entityManager.close()` を呼び出していることが原因です。`entityManager` は `doOpen()` の中でのみ代入されるため、オープンされていなければ `null` のままです。

このnullチェックは以前は存在していましたが、null許容性アノテーションをJSpecifyへ移行するコミット [551e26d](https://github.com/spring-projects/spring-batch/commit/551e26d1c31e561af62dc145076eeeccdb6ecdbf)（[#4673](https://github.com/spring-projects/spring-batch/issues/4673)）で削除されました。JSpecifyは、`@Nullable` などでnullになり得るかどうかを型に明示するためのアノテーション群です。

```java
// 変更前（親コミット 76e723e）
protected void doClose() {
    if (this.entityManager != null) {
        this.entityManager.close();
    }
}

// 変更後（551e26d）
protected void doClose() {
    this.entityManager.close();
}
```

同じコミットで、`entityManager` フィールドには `@Nullable` が付与されています。つまり「nullになり得る」と明示しながら、nullを処理するコードは削除されたことになります。報告者は、このコミットの目的はアノテーションの移行のみで、実行時の動作を変える意図はなかったと推測しています。

## 対応方針

### issueで示された方針

`JpaCursorItemReader#doClose()` から削除されたnullチェックを復元する案が示されています。メンテナーは、アイテムストリームはクローズ前にオープンされることが期待されるとしつつ、今回のユースケースに対応するため、防御的なnullチェックを復元すべきだと回答しています。

### diffで確認できる変更内容

[PR #5541](https://github.com/spring-projects/spring-batch/pull/5541) の差分では、`JpaPagingItemReader` の `doClose()` に同じ形のnullチェックが追加されています。

```java
@Override
protected void doClose() throws Exception {
    if (this.entityManager != null) {
        this.entityManager.close();
    }
    super.doClose();
}
```

- `entityManager` が `null` の場合はクローズ処理をスキップし、親クラスの `super.doClose()` は従来どおり呼び出します。
- 静的解析の警告を抑制していた `@SuppressWarnings("DataFlowIssue")` を削除しています。
- テストとして `JpaPagingItemReaderTests` を新規追加し、未オープンのリーダーに `close()` を呼んでも例外が発生しないことを検証しています。

### issue本文とdiffの齟齬

**issueの報告対象と、diffで変更されているクラスが異なります。**

| クラス | issue本文 | diff（PR #5541） |
|---|---|---|
| `JpaCursorItemReader` | 報告対象。nullチェックの復元を提案 | 変更なし |
| `JpaPagingItemReader` | 言及なし | nullチェックを追加 |

同種の問題を `JpaPagingItemReader` にも横展開して修正したものと推測されますが、入力情報に経緯の説明はありません。また、`JpaCursorItemReader` 側の修正は、今回のdiffからは確認できません。

### アップグレード時の確認ポイント

マイルストーンは6.1.0-M2で、6.0.x系へのバックポート対象を示すラベル（`for: backport-to-6.0.x`）も付いています。ただし、バックポートの実施状況や対象バージョンは入力情報からは分かりません。`JpaCursorItemReader` を使っている場合は、適用するバージョンの `doClose()` にnullチェックが入っているかを確認すると確実です。

## バグの発生タイミング

以下は、報告対象である `JpaCursorItemReader` についての情報です。

- **バグが発生したSpring Batchのバージョン**: 6.0.4（報告環境はSpring Boot 4.1.0、Java 17）。6.0より前は問題がなかったとされていますが、最初に影響を受けたリリースはissueに明記されていません。
- **バグが発生したコミット**: [551e26d1c31e561af62dc145076eeeccdb6ecdbf](https://github.com/spring-projects/spring-batch/commit/551e26d1c31e561af62dc145076eeeccdb6ecdbf)（"Migrate nullability annotations to JSpecify"、[#4673](https://github.com/spring-projects/spring-batch/issues/4673)）

`JpaPagingItemReader` のnullチェックがいつから欠けていたかは、入力情報からは特定できません。
