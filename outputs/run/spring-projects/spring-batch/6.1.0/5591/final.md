*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 22:54:40に生成されました。*

# チャンクが2つのデリゲートにまたがる場合、再起動時にCompositeItemReaderがアイテムを再度読み込む

## 課題概要

`CompositeItemReader` で複数のリーダーを連結しているとき、1つのチャンクが2つのリーダーにまたがると、**コミット済みのアイテムがジョブの再起動時にもう一度読み込まれる**というバグです（[#5591](https://github.com/spring-projects/spring-batch/issues/5591)、修正PR: [#5593](https://github.com/spring-projects/spring-batch/pull/5593)）。

**用語の補足**

- **`CompositeItemReader`**: 複数のリーダーを登録順に読み込むリーダーです。1つ目を読み終えると2つ目に進みます。連結される個々のリーダーを「デリゲート」と呼びます。
- **`ItemStream#update` と `ExecutionContext`**: `update` は、「何件目まで読んだか」などの状態を `ExecutionContext` に保存するメソッドで、チャンクごとに呼ばれます。再起動時は、保存された状態をもとに続きから読み込みます。

### 再現例

`reader1`（`a1`、`a2`、`a3`）と `reader2`（`b1`、`b2`）を連結し、2件ずつ読み込む場合の流れです。

```plantuml
@startuml
participant "呼び出し側" as Step
participant "CompositeItemReader" as Composite
participant "reader1\n(a1, a2, a3)" as R1
participant "reader2\n(b1, b2)" as R2
database "ExecutionContext" as EC

== 1番目のチャンク ==
Step -> Composite : read() × 2
Composite -> R1 : a1、a2 を読み込み
Step -> Composite : update()
Composite -> R1 : update()
R1 -> EC : 2件読み込み済み

== 2番目のチャンク（2つのデリゲートにまたがる） ==
Step -> Composite : read() × 2
Composite -> R1 : a3 を読み込み
Composite -> R2 : b1 を読み込み
Step -> Composite : update()
Composite -> R2 : update()
R2 -> EC : 1件読み込み済み
note over R1, EC
  reader1 の update() は呼ばれず、
  保存状態は「2件読み込み済み」のまま
end note

== 再起動 ==
Step -> Composite : open()、read()
Composite -> R1 : a3 を再度読み込み（重複）
Composite -> R2 : b2 を読み込み
@enduml
```

2番目のチャンク終了時の保存状態と、再起動後の動作を比べると次のとおりです。

| デリゲート | 期待される保存状態 | 実際の保存状態 | 再起動後に読まれるアイテム（期待） | 再起動後に読まれるアイテム（実際） |
|---|---|---|---|---|
| `reader1` | 3件読み込み済み | 2件読み込み済み | なし | `a3` |
| `reader2` | 1件読み込み済み | 1件読み込み済み | `b2` | `b2` |
| **全体** | - | - | `[b2]` | `[a3, b2]` |

### 業務への影響

次の条件がそろうジョブは、影響を受ける可能性があります。

- `CompositeItemReader` で、読み込み位置を保存する（ステートフルな）リーダーを複数連結している。例えば、`FlatFileItemReader` や `JdbcCursorItemReader` を、`saveState` が既定の `true` のまま使っている場合です
- デリゲートの切り替わりがチャンクの途中で起こる
- その切り替わりを含むチャンクのコミット後に失敗し、ジョブを再起動する

issue に実害の記載はありませんが、書き込み処理が同じアイテムの再処理を考慮していない場合は、二重登録などにつながる可能性があります。

修正は 6.1.0 に入る予定なので、該当するジョブがあれば適用を検討してください。適用するまでは、ジョブを再起動したときに、デリゲートの切り替わり付近のアイテムが重複して処理されていないか確認してください。あわせて、書き込み処理が同じアイテムの再処理に耐えられるかも確認してください。

## 原因

修正前の `CompositeItemReader#update` は、現在読み込み中のデリゲート（`currentDelegate`）の `update` だけを呼び出していました。

再現例の2番目のチャンクでは、`a3` の後に `b1` を読んだ時点で、現在のデリゲートが `reader2` に移っています。そのためチャンク終了時に保存されるのは `reader2` の状態だけで、`reader1` は1番目のチャンク終了時の「2件読み込み済み」のまま残ります。再起動時はこの古い状態から復元されるため、`a3` が再度読み込まれます。

## 対応方針

issue が求める動作は、チャンク終了時に両方のデリゲートの状態を保存し、再起動時に `b2` から再開することです。

### 修正内容

`CompositeItemReader` の `update` が、現在のデリゲートだけでなく、**先頭から現在のデリゲートまで**を順に更新するように変更されました。これにより、チャンクの途中で読み終えたデリゲートの最終状態も保存されます。

```java
for (ItemStreamReader<? extends T> delegate : this.delegates) {
    delegate.update(executionContext);
    if (delegate == this.currentDelegate) {
        break;
    }
}
```

再現例では `reader1` と `reader2` の両方が更新されるため、再起動後に読まれるのは `b2` だけになります。

現在のデリゲートを更新した時点でループを抜けるため、まだ読み始めていない後続のデリゲートは更新されません。

### テスト

issue の再現手順と同じ流れのテスト `testCompositeItemReaderRestartWhenChunkSpansDelegates` が追加され、再起動後に読み込まれるアイテムが `b2` だけになることを検証しています。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: issue に明記されていません。`for: backport-to-6.0.x` ラベルが付いているため、6.0.x にも影響すると推測されます。`CompositeItemReader` は 5.2 で追加されたクラスですが、5.2.x に同じ問題があるかは issue と diff からは確認できません。5.2.x を使っている場合は、手元のバージョンの `update` の実装を確認するとよいでしょう。
- **バグが発生したコミット**: issue と diff からは特定できないため、リンクは記載していません。

修正側のマイルストーンは 6.1.0 です。6.0.x へのバックポートが完了しているか、どのバージョンに含まれるかは、issue と diff からは確認できません。6.0.x を使っている場合は、6.0.x のリリースノートで [#5591](https://github.com/spring-projects/spring-batch/issues/5591) の有無を確認してください。
