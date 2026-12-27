# Jackson execution context serializers fail to deserialize arrays they serialized

**Issue番号**: #5636
**状態**: closed | **作成者**: shinseongsu | **作成日**: 2026-11-02
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5636

## 内容

**Bug description**

`JacksonExecutionContextStringSerializer` and `Jackson2ExecutionContextStringSerializer` serialize arrays in the execution context without any error, but fail to deserialize them. Since the context is only read back on restart (or when a step execution is reloaded), the problem shows up late: the job runs fine, and the restart fails.

With `JacksonExecutionContextStringSerializer`:

```
tools.jackson.databind.exc.InvalidTypeIdException: Could not resolve type id '[Ljava.lang.String;' as a subtype of `java.lang.Object`: Configured `PolymorphicTypeValidator` (of type `tools.jackson.databind.jsontype.BasicPolymorphicTypeValidator`) denied resolution
```

With `Jackson2ExecutionContextStringSerializer`:

```
com.fasterxml.jackson.databind.JsonMappingException: The class with [Ljava.lang.String; and name of [Ljava.lang.String; is not trusted. ...
```

The same happens with primitive arrays (`int[]` has the type id `[I`).

The validator in `JacksonExecutionContextStringSerializer` allows subtypes by package prefix (`java.lang.`, `java.util.`, ...), and the type id of an array starts with `[`, so `String[]` is rejected even though `String` is allowed. `Jackson2ExecutionContextStringSerializer` checks the class name against a fixed set, which does not contain array types either.

**Environment**

Spring Batch `main` (6.1.0-SNAPSHOT), Java 25.

**Steps to reproduce**

```java
@Test
void arrayRoundTrip() throws IOException {
	JacksonExecutionContextStringSerializer serializer = new JacksonExecutionContextStringSerializer();
	Map<String, Object> context = Map.of("names", new String[] { "a", "b" });

	ByteArrayOutputStream out = new ByteArrayOutputStream();
	serializer.serialize(context, out); // works

	serializer.deserialize(new ByteArrayInputStream(out.toByteArray())); // throws InvalidTypeIdException
}
```

**Expected behavior**

Data that the serializer writes should be readable again. Arrays whose component type is already trusted (for example `String[]`, `Long[]`, primitive arrays) should be deserialized.

**Possible fix**

Allow array types when their component type passes the existing rules, rather than allowing all arrays with `allowIfSubTypeIsArray()`, so that the trusted set does not get wider than it is today:

- `JacksonExecutionContextStringSerializer`: add a rule to the `PolymorphicTypeValidator` that accepts primitive arrays and arrays of the allowed packages.
- `Jackson2ExecutionContextStringSerializer`: in `TrustedTypeIdResolver`, accept an array type when its component type is trusted.

I can submit a PR for this.


## コメント

### コメント 1 by shinseongsu (2026-11-02)

PR: #5637
