*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:53:12に生成されました）*

# JpaCursorItemReader.doClose()でentityManagerのnullチェックが欠落している

**Issue番号**: #5486
**状態**: closed | **作成者**: pgcalixto | **作成日**: 2026-08-07
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5486

## 内容

**バグの説明**

`JpaCursorItemReader#doClose()`は、`entityManager`フィールドに`@Nullable`アノテーションが付与されており、`doOpen()`内でのみ代入されるにもかかわらず、nullチェックなしで`this.entityManager.close()`を呼び出しています。`open(ExecutionContext)`が一度も呼び出されていないリーダーに対して`close()`が呼び出されると、`NullPointerException`がスローされ、それを`AbstractItemCountingItemStreamItemReader#close()`がキャッチして`ItemStreamException: Error while closing item reader`として再ラップします。

一度もオープンされていないリーダーに対して`close()`を呼び出すことは、エッジケースではありません。これは通常のSpring Beanのライフサイクルです。`close()`メソッドはコンテナによって推論された`destroy`メソッドであり、`ApplicationContext`のシャットダウン時に、そのリーダーのステップが実行されたかどうかに関係なく、すべてのシングルトン`ItemReader` Beanに対して呼び出されます。問題は、多数のジョブ/ステップをBeanとして定義しながら、アプリケーションの1回の実行につき1つのジョブしか実行しないアプリケーション（CLI駆動のバッチアプリでよくあるパターン）でこれが発生する場合です。この場合、実行されなかったステップに属するすべての`JpaCursorItemReader`もクローズされ、現在は例外をスローするようになっています。

このnullチェックは以前は存在していましたが、コミット 551e26d1c31e561af62dc145076eeeccdb6ecdbf（"Migrate nullability annotations to JSpecify"、課題 [#4673](https://github.com/spring-projects/spring-batch/issues/4673)）で削除されました。このコミットの目的は、null許容性アノテーションの移行のみであり、実行時の動作を変更することではなかったと私は考えています。

変更前（親コミット 76e723e）:

```java
private EntityManager entityManager;
...
@Override
protected void doClose() {
    if (this.entityManager != null) {
        this.entityManager.close();
    }
}
```

変更後（551e26d、現在のmainにも依然として存在 / 6.0.4でリリース済み）:

```java
private @Nullable EntityManager entityManager;
...
@Override
protected void doClose() {
    this.entityManager.close();
}
```

`entityManager`フィールドには、そのnullを処理するコードパスを削除したまさに同じコミットで、明示的に`@Nullable`アノテーションが付与されています。

**環境**

- Spring Batch: 6.0.4
- Spring Boot: 4.1.0
- Java: 17
- データベース: 任意のリレーショナルデータベース

**再現手順**

方法1:

1. MCVEのzipをダウンロードして展開します
2. 次のコマンドでいずれか（または両方）のジョブを実行します: `mvn spring-boot:run -Dspring-boot.run.arguments="jobName=productJob"` または `mvn spring-boot:run -Dspring-boot.run.arguments="jobName=customerJob"`
3. アプリケーションのシャットダウン中に、`ItemStreamException: Error while closing item reader.`という警告ログを確認します

方法2:

1. Spring Batchスターターを使用して、Spring Bootベースのプロジェクトを作成します
2. `JpaCursorItemReader`を使用するステップを持つジョブを2つ作成します
3. 実行するジョブをアプリケーション引数から取得し、要求されたジョブを実行する`CommandLineRunner`を作成します
4. アプリケーションのシャットダウン中に、`ItemStreamException: Error while closing item reader.`という警告ログを確認します

方法3:

1. `JpaCursorItemReader`を（例えば`JpaCursorItemReaderBuilder`を使って）構築しますが、`open(ExecutionContext)`は一度も呼び出しません。
2. それに対して`close()`を呼び出します。直接呼び出すか、または、所有するステップが一度も実行されなかったシングルトンBeanとしてSpringコンテナに破棄させることで暗黙的に呼び出します。
3. `ItemStreamException: Error while closing item reader.`としてラップされた`NullPointerException`を確認します。

**期待される動作**

一度もオープンされていない`JpaCursorItemReader`に対する`close()`の呼び出しは、6.0より前と同様に、何も行わない（no-op）べきです。

**最小限の完全な再現可能な例**

MCVE（Minimal Complete Verifiable Example）:

- [spring-batch-mcve.zip](https://github.com/user-attachments/files/30836105/spring-batch-mcve.zip)

次のコマンドで実行します:

```bash
mvn spring-boot:run -Dspring-boot.run.arguments="jobName=productJob"
mvn spring-boot:run -Dspring-boot.run.arguments="jobName=customerJob"
```

想定されるログ:

```
WARN --- [           main] o.s.b.f.support.DisposableBeanAdapter    : Custom destroy method 'close' on bean with name 'productReader' propagated an exception: org.springframework.batch.infrastructure.item.ItemStreamException: Error while closing item reader
```

代替となる別の最小限の例:

```java
import jakarta.persistence.EntityManagerFactory;
import org.junit.jupiter.api.Test;
import org.springframework.batch.infrastructure.item.ItemStreamException;
import org.springframework.batch.infrastructure.item.database.JpaCursorItemReader;
import org.springframework.batch.infrastructure.item.database.builder.JpaCursorItemReaderBuilder;

import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.mock;

class JpaCursorItemReaderCloseWithoutOpenTest {

	@Test
	void closingAReaderThatWasNeverOpenedThrows() {
		EntityManagerFactory entityManagerFactory = mock(EntityManagerFactory.class); // never invoked before close()

		JpaCursorItemReader<Object> reader = new JpaCursorItemReaderBuilder<>()
			.name("reader")
			.entityManagerFactory(entityManagerFactory)
			.queryString("select o from Object o")
			.build();

		// open(executionContext) is never called here, mirroring a bean whose
		// step never executed in the current process run
		assertThrows(ItemStreamException.class, reader::close);
	}
}
```

結果のスタックトレース:

```
org.springframework.batch.infrastructure.item.ItemStreamException: Error while closing item reader
	at org.springframework.batch.infrastructure.item.support.AbstractItemCountingItemStreamItemReader.close(...)
Caused by: java.lang.NullPointerException: Cannot invoke "jakarta.persistence.EntityManager.close()" because "this.entityManager" is null
	at org.springframework.batch.infrastructure.item.database.JpaCursorItemReader.doClose(...)
```

**修正案**

551e26d1c31e561af62dc145076eeeccdb6ecdbf で削除されたnullチェックを復元します:

```java
@Override
protected void doClose() {
    if (this.entityManager != null) {
        this.entityManager.close();
    }
}
```


## コメント

### コメント 1 by dhritimanchakra (2026-08-08)

こんにちは。この課題を私に割り当てていただけないでしょうか。ぜひ対応したいです。

### コメント 2 by fmbenhassine (2026-08-25)

この課題を報告していただきありがとうございます。

アイテムストリームはクローズされる前にオープンされることが期待されますが、言及されたユースケースに対応するために、その防御的なnullチェックの呼び出しは復元されるべきだと思います。

この修正を次のリリースに予定しました。
