---
name: code/cpp
description: C++ development following Google C++ Style Guide
invocation: auto
extensions: [".cpp", ".cc", ".cxx", ".c++", ".hpp", ".h", ".hxx"]
keywords: ["c++", "cpp", "cmake"]
---

# C++ (Google Style Guide)

Handoff: `next: done`.

**Concept.** C++ here follows the Google C++ Style Guide: one consistent look, ownership the type system can see, and no
language feature whose cost or failure mode the reader can't see at the call site. This node narrows [[code]] to C++,
and every [[code]] axiom (CD1–CD9) still binds. A C++ bug follows [[code/debugging]]; security review starts at
[[code/security]].

## Layout and naming

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| CP1 | **Lines are at most 80 characters**, except URLs, paths, long string literals and `#include` lines | No other line exceeds 80 columns |
| CP2 | **Format as below**: 2-space indent and no tabs, the brace on the same line, a space after keywords, none between a function name and its paren, `*`/`&` attached to the type | `clang-format --style=Google` leaves the file unchanged |
| CP3 | **Names follow the naming table** | Every new name matches its row |
<!-- prettier-ignore-end -->

| Type                              | Style                   | Example                          |
| --------------------------------- | ----------------------- | -------------------------------- |
| Files                             | lowercase, underscores  | `my_class.cc`, `my_class.h`      |
| Types (class/struct/enum/typedef) | CamelCase               | `MyClass`, `UrlTable`            |
| Variables                         | lowercase_underscores   | `table_name`, `num_errors`       |
| Class members                     | trailing underscore     | `table_name_`, `count_`          |
| Struct members                    | no underscore           | `table_name`                     |
| Constants                         | k + CamelCase           | `kDaysInWeek`, `kMaxSize`        |
| Functions                         | CamelCase               | `AddTableEntry()`, `DeleteUrl()` |
| Accessors/mutators                | lowercase like variable | `count()`, `set_count()`         |
| Namespaces                        | lowercase               | `websearch::index`               |
| Macros                            | ALL_CAPS                | `MY_MACRO_NAME`                  |

```cpp
if (condition) {
  DoSomething();
} else {
  DoOther();
}

void MyFunction(int arg);
char* str;
const std::string& name;

MyClass::MyClass(int value)
    : member_(value),
      other_(0) {
}
```

| Rule | In                                               | Out                                                       | Source |
| ---- | ------------------------------------------------ | --------------------------------------------------------- | ------ |
| CP1  | A long URL in a comment left on one line         | A function call run past column 80 because "it's clearer" | U      |
| CP2  | `char* str;`                                     | `char *str;`                                              | U      |
| CP3  | `count_` for a class member, `count` in a struct | `m_count` in a class, `count_` in a plain struct          | U      |

## Headers

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| CP4 | **Every header is guarded**: `#ifndef PROJECT_PATH_FILE_H_` … `#endif  // PROJECT_PATH_FILE_H_`, or `#pragma once` (non-standard but widely supported) | Every `.h` starts with a guard or `#pragma once` |
| CP5 | **Includes come in five groups**: the related header, C system, C++ standard library, other libraries, project headers. Alphabetized within a group, a blank line between groups | Include blocks follow that order |
| CP6 | **Break include cycles with forward declarations** where a pointer or reference is enough | No header includes another only to name a type it uses by pointer |
<!-- prettier-ignore-end -->

```cpp
#include "foo/bar/my_class.h"  // 1. related header (for .cc files)

#include <unistd.h>            // 2. C system

#include <string>              // 3. C++ standard library
#include <vector>

#include <gtest/gtest.h>       // 4. other libraries

#include "foo/bar/other.h"     // 5. project headers
```

| Rule | In                                                  | Out                                                     | Source |
| ---- | --------------------------------------------------- | ------------------------------------------------------- | ------ |
| CP5  | `<string>` before `<vector>`, blank line after      | `"foo/bar/other.h"` above `<string>`                    | U      |
| CP6  | `class Foo;` in the header, `#include` in the `.cc` | `#include "foo.h"` in a header that only holds a `Foo*` | U      |

## Classes and functions

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| CP7 | **Members are ordered**: `public` before `private`; within each, types and aliases, constants, constructors/assignment/destructor, other methods, then data members | Class bodies follow that order |
| CP8 | **Single-argument constructors are `explicit`** | No one-argument constructor lacks `explicit` |
| CP9 | **Copy and move are stated**: `= default` or `= delete`, never left implicit; a class that owns a resource implements move construction and assignment | Every resource-owning class declares all four |
| CP10 | **Data members are `private`** (structs excepted) | No `public:` data member in a class |
| CP11 | **No virtual calls in constructors or destructors** | No virtual method is called from a ctor or dtor |
| CP12 | **Parameters**: inputs by value or `const&`, outputs by pointer or non-const `&`, inputs before outputs; prefer returning a value over an output parameter | No output parameter where a return value would do |
| CP13 | **`const` wherever it applies**: parameters and methods that don't mutate are marked `const` | Every non-mutating method is `const` |
<!-- prettier-ignore-end -->

```cpp
class MyClass {
 public:
  using ValueType = int;
  static constexpr int kMaxSize = 100;

  explicit MyClass(int value);
  MyClass(const MyClass&) = delete;
  MyClass& operator=(const MyClass&) = delete;
  ~MyClass();

  void DoSomething();
  int count() const { return count_; }
  void set_count(int c) { count_ = c; }

 private:
  int count_;
  std::string name_;
};

std::vector<int> ProcessData(const std::string& input);  // prefer this
void ProcessData(const std::string& input, std::vector<int>* output);  // when a return won't do
```

| Rule | In                                                        | Out                                                          | Source |
| ---- | --------------------------------------------------------- | ------------------------------------------------------------ | ------ |
| CP8  | `explicit MyClass(int value);`                            | `MyClass(int value);`: `MyClass m = 5;` compiles silently    | U      |
| CP12 | `std::vector<int> ProcessData(const std::string& input);` | `void ProcessData(std::string input, std::vector<int>& out)` | U      |

## Modern C++

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| CP14 | **`nullptr`**, never `NULL` or `0` for pointers | No `NULL` in new code |
| CP15 | **`auto` only when the type is obvious** from the right-hand side (iterators, lambdas, `make_unique`) | Each `auto` has its type visible on the same line |
| CP16 | **Range-based `for`** over index or iterator loops where the index isn't needed; `++it`, not `it++`, when iterators are needed | No index loop that never reads the index |
| CP17 | **`constexpr` for named compile-time constants**; a value used once stays inline ([[code/discouraged-patterns]] DP4) | No `#define` or `const` global for a compile-time value; no `constexpr` with one use |
| CP18 | **Ownership is RAII**: smart pointers (`std::make_unique`), never raw `new`/`delete` | No `new` or `delete` outside a smart-pointer factory |
| CP19 | **C++ casts only**: `static_cast` and friends, never `(int)y` | No C-style cast in new code |
| CP20 | **No `using namespace`**; `using std::string;` is fine in a `.cc` file, never in a header | No `using namespace` anywhere; no `using` declaration in a header |
| CP21 | **No exceptions, and no RTTI unless necessary** (Google-specific) | No `throw`, `try` or `dynamic_cast` without a stated reason |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| CP15 | `auto it = container.begin();` | `auto result = Compute();`: the reader can't see the type | U |
| CP17 | `constexpr int kBufferSize = 1024;` used by two functions; a one-off `Reserve(64)` inline | `#define BUFFER_SIZE 1024`; a `constexpr` for a value used once (DP4) | U |
| CP18 | `auto obj = std::make_unique<MyClass>();` | `MyClass* obj = new MyClass();` with a `delete` later | U |
| CP19 | `int x = static_cast<int>(y);` | `int x = (int)y;` | U |
| CP20 | `using std::string;` at the top of `parser.cc` | `using namespace std;` in `parser.h` | U |
<!-- prettier-ignore-end -->

## Comments

Interface comments say what a class or function does for its caller; everything else follows [[code]] CD4 (why, not
what).

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| CP22 | **A class comment states its purpose and use in one or two sentences** | Every public class has one, at most two sentences |
| CP23 | **A function comment states what the caller gets**: inputs, return value and failure value, not how it works | Each declared function's comment names its return and failure cases |
| CP24 | **Inline comments only for tricky code**, saying why (CD4) | No inline comment restates the line below |
<!-- prettier-ignore-end -->

| Rule | In                                                               | Out                                           | Source |
| ---- | ---------------------------------------------------------------- | --------------------------------------------- | ------ |
| CP23 | `// Returns the Foo with the given id, or nullptr if not found.` | `// Loops over the map and compares each id.` | U      |
| CP24 | `// Reserve first: the copy below would reallocate 3x.`          | `// Increment the counter.` above `++count_;` | U      |

## Build and platform

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| CP25 | **CMake sets the standard and warnings**: `cmake_minimum_required(VERSION 3.20)`, `CMAKE_CXX_STANDARD 20` with `CMAKE_CXX_STANDARD_REQUIRED ON`, and `/W4` (MSVC) or `-Wall -Wextra -Wpedantic` | The top `CMakeLists.txt` has all three |
| CP26 | **Windows headers**: define `WIN32_LEAN_AND_MEAN` and `NOMINMAX` before `<windows.h>`; pass wide strings (`std::wstring`, `L"..."`) to Win32 APIs; prefer `std::filesystem` over Win32 path APIs | Every `<windows.h>` include is preceded by both defines |
<!-- prettier-ignore-end -->

```cmake
cmake_minimum_required(VERSION 3.20)
project(MyProject LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(MSVC)
  add_compile_options(/W4)
else()
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()
```

| Rule | In                                                               | Out                                                                      | Source |
| ---- | ---------------------------------------------------------------- | ------------------------------------------------------------------------ | ------ |
| CP25 | MSVC build at `/W4`, GCC and Clang at `-Wall -Wextra -Wpedantic` | Warnings only on Linux; the MSVC build at its default level              | U      |
| CP26 | `std::filesystem::path p = L"C:\\path\\to\\file";`               | `std::string` passed to `CreateFileW`; `max()` broken by the `max` macro | U      |

Part of [[code]]: its axioms CD1–CD9 bind this node.
