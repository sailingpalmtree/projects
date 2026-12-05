"""Authored lessons and deterministic checks, shared by the app and runner."""

from copy import deepcopy


CPP_CONTEXT = r"""
#include <algorithm>
#include <cmath>
#include <cctype>
#include <iomanip>
#include <iostream>
#include <memory>
#include <optional>
#include <queue>
#include <sstream>
#include <string>
#include <type_traits>
#include <vector>
struct Trail { std::string name; double km; double ascent_m = 0; };
"""

PY_CONTEXT = """
from dataclasses import dataclass
from collections import deque
from typing import Optional
import math
@dataclass
class Trail:
    name: str
    km: float
    ascent_m: float = 0
"""


def case(label, cpp, python, expected):
    return {"label": label, "cpp": cpp, "python": python, "expected": expected}


def lesson(id, chapter, title, outcome, concepts, explanation, steps,
           cpp, python, cpp_solution, python_solution, cases, hints, transfer,
           python_note=""):
    return {
        "id": id, "chapter": chapter, "title": title, "outcome": outcome,
        "concepts": concepts, "explanation": explanation, "steps": steps,
        "starter": {"cpp": cpp.strip() + "\n", "python": python.strip() + "\n"},
        "solution": {"cpp": cpp_solution.strip() + "\n", "python": python_solution.strip() + "\n"},
        "cases": cases, "hints": hints, "transfer": transfer,
        "python_note": python_note,
    }


LESSONS = [
    lesson(
        "trail-distance", "01 · Trail essentials", "Measure a trail",
        "Add up the measured segments of a trail.",
        ["Functions", "Loops", "Vectors"],
        "A mapped trail is a series of points. The app already measures the distance "
        "between each pair of neighboring points in kilometres. Your function adds "
        "those segments. You own the calculation; the map and geographic math are supplied.\n\n"
        "A vector is an ordered collection. For now, read const std::vector<double>& "
        "as 'a borrowed, read-only list of numbers'; mission 6 unpacks that notation. "
        "A range-based loop visits each value once. "
        "Keep a running total outside the loop, and return it after the loop finishes. "
        "There is no UI code to write.",
        ["Predict the total for the sample segments.",
         "Keep a running total as you visit each segment.",
         "Return the total and run the checks.",
         "Choose another Acadia trail. Compare its total with your prediction."],
        """double total_distance(const std::vector<double>& segments) {
    double total = 0.0;
    for (double segment : segments) {
        // Add this segment to the running total.
    }
    return total;
}""",
        """def total_distance(segments):
    total = 0.0
    for segment in segments:
        pass  # Add this segment to the running total.
    return total""",
        """double total_distance(const std::vector<double>& segments) {
    double total = 0.0;
    for (double segment : segments) total += segment;
    return total;
}""",
        """def total_distance(segments):
    total = 0.0
    for segment in segments:
        total += segment
    return total""",
        [case("Three trail segments", "total_distance({0.4, 0.7, 0.3})", "total_distance([0.4, 0.7, 0.3])", 1.4),
         case("An empty route", "total_distance({})", "total_distance([])", 0.0),
         case("A short connector", "total_distance({0.125})", "total_distance([0.125])", 0.125)],
        ["The current loop reads each segment but never changes total.",
         "Inside the loop, update total using its old value and segment.",
         "The update can be written total += segment; in C++, or total += segment in Python."],
        "Make a second function that counts how many segments are longer than 0.5 km. Try it on two trails."
    ),
    lesson(
        "miles", "01 · Trail essentials", "Speak your own units",
        "Convert the selected trail's kilometres to miles.",
        ["Parameters", "Return values", "Units"],
        "A function can transform one value into another. Here the input is a distance "
        "in kilometres and the output is miles. One mile is 1.609344 kilometres.\n\n"
        "Write down the units before choosing multiplication or division. "
        "A kilometre is shorter than a mile, so the number of miles should be smaller.",
        ["Use 1.609344 kilometres for each mile.",
         "Return the converted number; the app handles display.",
         "Run the checks, including the zero-distance case.",
         "Choose a trail and estimate its miles before checking the result."],
        "double to_miles(double kilometres) {\n    return 0.0;\n}",
        "def to_miles(kilometres):\n    return 0.0",
        "double to_miles(double kilometres) { return kilometres / 1.609344; }",
        "def to_miles(kilometres):\n    return kilometres / 1.609344",
        [case("One mile", "to_miles(1.609344)", "to_miles(1.609344)", 1.0),
         case("No distance", "to_miles(0)", "to_miles(0)", 0.0),
         case("A longer route", "to_miles(8.04672)", "to_miles(8.04672)", 5.0)],
        ["The answer should be smaller than the kilometre value.",
         "Divide kilometres by the number of kilometres in one mile.",
         "Return kilometres / 1.609344."],
        "Write the inverse conversion, then explain why converting there and back should approximately recover the input.",
    ),
    lesson(
        "trail-filter", "01 · Trail essentials", "Find a hike for this afternoon",
        "Count trails within a chosen distance budget.",
        ["Conditions", "Collections", "Boundary cases"],
        "A filter makes a collection useful. Count each trail whose distance is at most "
        "the limit. 'At most' includes a trail exactly at the limit.\n\n"
        "The checks below use small practice distances, not official recommended hikes. "
        "The same function shape works on a real trail library.",
        ["Start a count at zero.",
         "For each distance within the limit, add one.",
         "Return the count and run the checks.",
         "Try a new distance limit. Which trails would make your afternoon shortlist?"],
        "int count_trails(const std::vector<double>& distances, double limit) {\n    return 0;\n}",
        "def count_trails(distances, limit):\n    return 0",
        """int count_trails(const std::vector<double>& distances, double limit) {
    int count = 0;
    for (double distance : distances) if (distance <= limit) ++count;
    return count;
}""",
        "def count_trails(distances, limit):\n    return sum(1 for distance in distances if distance <= limit)",
        [case("Include the boundary", "count_trails({2, 5, 7}, 5)", "count_trails([2, 5, 7], 5)", 2),
         case("No matches", "count_trails({6, 8}, 3)", "count_trails([6, 8], 3)", 0),
         case("Empty library", "count_trails({}, 10)", "count_trails([], 10)", 0)],
        ["This is the same traversal pattern as summing segments, but the update is conditional.",
         "Compare distance <= limit, not distance < limit.",
         "Increment count only inside that condition, then return count after the loop."],
        "Build a second version that returns the matching distances in order from shortest to longest."
    ),
    lesson(
        "elevation", "02 · Understand the terrain", "Count the climbing, not the descent",
        "Calculate total ascent from a sequence of elevations.",
        ["Indexing", "Differences", "Edge cases"],
        "Total ascent is the sum of positive changes between consecutive elevation readings. "
        "For [10, 30, 20, 35], the gains are 20 and 15, for a total of 35 metres.\n\n"
        "These are clearly labeled practice elevations: the bundled NPS geometry does not "
        "include elevation. Real GPS elevation also needs careful noise handling.",
        ["Start at the second reading so a previous value exists.",
         "Compute current minus previous. Add only positive differences.",
         "Zero or one reading should produce zero ascent."],
        "double elevation_gain(const std::vector<double>& elevations) {\n    return 0.0;\n}",
        "def elevation_gain(elevations):\n    return 0.0",
        """double elevation_gain(const std::vector<double>& elevations) {
    double gain = 0;
    for (std::size_t i = 1; i < elevations.size(); ++i)
        gain += std::max(0.0, elevations[i] - elevations[i - 1]);
    return gain;
}""",
        """def elevation_gain(elevations):
    return sum(max(0, elevations[i] - elevations[i - 1]) for i in range(1, len(elevations)))""",
        [case("Up, down, up", "elevation_gain({10,30,20,35})", "elevation_gain([10,30,20,35])", 35.0),
         case("Only descending", "elevation_gain({30,20,10})", "elevation_gain([30,20,10])", 0.0),
         case("No readings", "elevation_gain({})", "elevation_gain([])", 0.0),
         case("One reading", "elevation_gain({10})", "elevation_gain([10])", 0.0)],
        ["An ascent is a positive change, not simply the last height minus the first.",
         "Compare elevations[i] with elevations[i - 1], starting with i = 1.",
         "Add max(0, current - previous) for each adjacent pair."],
        "Calculate total descent in a separate function. What does ascent minus descent tell you?",
    ),
    lesson(
        "trail-types", "02 · Understand the terrain", "Give a trail a useful shape",
        "Represent a named trail as structured data.",
        ["Structs", "Types", "Type aliases"],
        "Related values belong together. The supplied Trail type has name (text), km "
        "(distance), and ascent_m (metres, defaulting to zero). A struct describes a "
        "new type; an individual Trail is a value of that type.\n\n"
        "A type alias gives an existing type a readable name: using Kilometres = double; "
        "(the older spelling is typedef double Kilometres;). An alias alone does not "
        "prevent mixing kilometres and metres; a distinct wrapper type can do that later.\n\n"
        "In Python the supplied dataclass offers the same named fields, but Python's "
        "runtime type behavior differs from C++.",
        ["Construct a Trail from the arguments.", "Set ascent_m to zero.",
         "Return the Trail value. Do not print it."],
        "Trail make_trail(std::string name, double km) {\n    return Trail{};\n}",
        "def make_trail(name, km):\n    return Trail('', 0)",
        "Trail make_trail(std::string name, double km) { return Trail{name, km, 0}; }",
        "def make_trail(name, km):\n    return Trail(name, km, 0)",
        [case("Keep the name", 'make_trail("Ocean Path", 3.2).name', 'make_trail("Ocean Path", 3.2).name', "Ocean Path"),
         case("Keep the distance", 'make_trail("Jordan", 5.1).km', 'make_trail("Jordan", 5.1).km', 5.1),
         case("Default ascent", 'make_trail("Short", 1).ascent_m', 'make_trail("Short", 1).ascent_m', 0.0)],
        ["The Trail definition is supplied above your function; open 'Supplied tools' to inspect it.",
         "C++ aggregate construction uses Trail{name, km, 0}. Python calls Trail(name, km, 0).",
         "Return that newly constructed object rather than an empty Trail."],
        "Sketch a Campsite type with fields that you would actually want to record.",
    ),
    lesson(
        "references", "03 · Work with living data", "Change the original, not a copy",
        "Rename an existing trail through a reference.",
        ["References", "Mutation", "const"],
        "In C++, Trail& means this parameter refers to an existing Trail rather than "
        "receiving an independent copy. Assigning to its name changes the original. "
        "const std::string& borrows the new name without permitting this function to change it.\n\n"
        "In Python, a parameter is bound to the supplied object. Updating an attribute "
        "mutates that object; rebinding the local parameter to another Trail does not.",
        ["Keep the provided C++ reference in the signature.",
         "Assign the new name to the supplied trail's name field.",
         "Do not create a replacement local Trail."],
        "void rename_trail(Trail& trail, const std::string& name) {\n    // Update the original trail.\n}",
        "def rename_trail(trail, name):\n    pass",
        "void rename_trail(Trail& trail, const std::string& name) { trail.name = name; }",
        "def rename_trail(trail, name):\n    trail.name = name",
        [case("Original is changed", '([]{ Trail t{"Old", 2}; rename_trail(t, "My hike"); return t.name; })()',
              '(lambda t: (rename_trail(t, "My hike"), t.name)[1])(Trail("Old", 2))', "My hike"),
         case("Distance is preserved", '([]{ Trail t{"Old", 2}; rename_trail(t, "New"); return t.km; })()',
              '(lambda t: (rename_trail(t, "New"), t.km)[1])(Trail("Old", 2))', 2.0)],
        ["You already have access to the original object. Use its field, not a new object.",
         "A field assignment is trail.name = name.",
         "Try changing Trail& to Trail in a scratch copy. Predict which check will fail, then run it."],
        "Explain the difference between changing an object's name and making your local variable refer to a different object.",
        "Python has no direct equivalent of C++ reference parameter syntax. This lesson compares attribute mutation with rebinding.",
    ),
    lesson(
        "packing", "03 · Work with living data", "Build a backpack that knows its weight",
        "Encapsulate a small piece of application state.",
        ["Classes", "Methods", "Encapsulation"],
        "A class can keep data and the operations on it together. Pack stores a running "
        "weight in kilograms. Its public methods allow adding a nonnegative weight and "
        "reading the total. Negative weights are ignored by this exercise's contract.\n\n"
        "Composition means building larger objects out of smaller ones. A future Trip "
        "could contain a Pack; it does not need to inherit from it.",
        ["Initialize the internal weight to zero.",
         "Implement add so negative values do not change the total.",
         "Implement weight as a read-only query."],
        """class Pack {
    double total_kg = 0;
public:
    void add(double kg) { }
    double weight() const { return 0; }
};""",
        """class Pack:
    def __init__(self):
        self.total_kg = 0
    def add(self, kg):
        pass
    def weight(self):
        return 0""",
        """class Pack {
    double total_kg = 0;
public:
    void add(double kg) { if (kg >= 0) total_kg += kg; }
    double weight() const { return total_kg; }
};""",
        """class Pack:
    def __init__(self):
        self.total_kg = 0
    def add(self, kg):
        if kg >= 0:
            self.total_kg += kg
    def weight(self):
        return self.total_kg""",
        [case("Empty pack", "Pack{}.weight()", "Pack().weight()", 0.0),
         case("Two items", "([]{ Pack p; p.add(1.2); p.add(0.8); return p.weight(); })()",
              "(lambda p: (p.add(1.2), p.add(0.8), p.weight())[-1])(Pack())", 2.0),
         case("Ignore negative weight", "([]{ Pack p; p.add(1); p.add(-5); return p.weight(); })()",
              "(lambda p: (p.add(1), p.add(-5), p.weight())[-1])(Pack())", 1.0)],
        ["Methods can read and change the object's stored total_kg.",
         "In C++, const after weight() means that query cannot modify ordinary member fields.",
         "In add, test kg >= 0 before adding it. In weight, return total_kg (self.total_kg in Python)."],
        "Add a remove operation. First decide what should happen if removal would make the weight negative.",
    ),
    lesson(
        "weather-window", "04 · Connect the outside world", "Find a forecast window",
        "Find the first forecast entry meeting a chosen rain-probability preference.",
        ["Search", "Sentinel values", "API data"],
        "The weather adapter supplies a sequence of hourly precipitation probabilities "
        "from zero to 100. Return the index of the first value at or below a user-selected "
        "threshold, or -1 if none matches.\n\n"
        "This is a preference filter, not a safe-to-hike assessment. A forecast grid "
        "point is not a guarantee of conditions along a mountain trail.",
        ["Read from the beginning so the first match is returned.",
         "Return an index, not the probability value.",
         "Return -1 after the search if there is no match."],
        "int first_window(const std::vector<int>& rain, int threshold) {\n    return -1;\n}",
        "def first_window(rain, threshold):\n    return -1",
        """int first_window(const std::vector<int>& rain, int threshold) {
    for (std::size_t i = 0; i < rain.size(); ++i) if (rain[i] <= threshold) return int(i);
    return -1;
}""",
        """def first_window(rain, threshold):
    for i, probability in enumerate(rain):
        if probability <= threshold:
            return i
    return -1""",
        [case("First matching hour", "first_window({80,60,20,10},30)", "first_window([80,60,20,10],30)", 2),
         case("Inclusive threshold", "first_window({30,20},30)", "first_window([30,20],30)", 0),
         case("No match", "first_window({90,80},20)", "first_window([90,80],20)", -1),
         case("No forecast entries", "first_window({},20)", "first_window([],20)", -1)],
        ["Stop as soon as a value passes your comparison.",
         "Return i when rain[i] <= threshold.",
         "Keep return -1 outside and after the loop so you do not stop on the first non-match."],
        "Adapt the search to require two consecutive matching hours. How should missing readings behave?",
    ),
    lesson(
        "export-name", "04 · Connect the outside world", "Make a dependable export name",
        "Create predictable filenames for trip exports.",
        ["Strings", "Validation", "Contracts"],
        "File exports need a clear naming contract. For this ASCII-only exercise: keep "
        "letters and digits, lowercase letters, replace spaces with hyphens, discard "
        "other characters, and return 'untitled' if nothing remains.\n\n"
        "This function is not a complete filesystem security boundary or Unicode "
        "normalizer. The application's server still controls where exports are written.",
        ["Build a separate output string.", "Handle each character according to the contract.",
         "Use the fallback when the output is empty."],
        "std::string export_name(const std::string& title) {\n    return \"untitled\";\n}",
        "def export_name(title):\n    return 'untitled'",
        """std::string export_name(const std::string& title) {
    std::string out;
    for (unsigned char c : title) {
        if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) out += char(c);
        else if (c >= 'A' && c <= 'Z') out += char(c - 'A' + 'a');
        else if (c == ' ') out += '-';
    }
    return out.empty() ? "untitled" : out;
}""",
        """def export_name(title):
    out = ''
    for c in title:
        if 'a' <= c <= 'z' or '0' <= c <= '9':
            out += c
        elif 'A' <= c <= 'Z':
            out += c.lower()
        elif c == ' ':
            out += '-'
    return out or 'untitled'""",
        [case("Readable title", 'export_name("Jordan Pond 2")', 'export_name("Jordan Pond 2")', "jordan-pond-2"),
         case("Discard punctuation", 'export_name("../Ocean!")', 'export_name("../Ocean!")', "ocean"),
         case("Empty title", 'export_name("")', 'export_name("")', "untitled")],
        ["Loop over the characters and append accepted or transformed characters to an output string.",
         "Distinguish ASCII uppercase, lowercase, digits, and spaces.",
         "Do not return the fallback until you have processed the whole title."],
        "Design tests for Unicode names and repeated spaces before changing the contract to support them.",
    ),
    lesson(
        "pointers", "05 · Identity & ownership", "What if no trail is selected?",
        "Handle an optional object without dereferencing nothing.",
        ["Pointers", "nullptr", "Identity"],
        "A C++ pointer can hold the address of an object, or nullptr to represent no object. "
        "Check it before accessing the object with ->. The const Trail* parameter does "
        "not own the Trail and must not delete it.\n\n"
        "Python uses None for absence here. This comparison is useful, but it does not "
        "make Python references equivalent to C++ raw pointers.",
        ["Return zero when selected is null (None in Python).",
         "Otherwise read km from the selected object.",
         "Do not allocate or delete anything."],
        "double selected_distance(const Trail* selected) {\n    return 0;\n}",
        "def selected_distance(selected):\n    return 0",
        "double selected_distance(const Trail* selected) { return selected ? selected->km : 0; }",
        "def selected_distance(selected):\n    return selected.km if selected is not None else 0",
        [case("No selection", "selected_distance(nullptr)", "selected_distance(None)", 0.0),
         case("Borrow an existing trail", '([]{ Trail t{"Pond",5.2}; return selected_distance(&t); })()',
              'selected_distance(Trail("Pond",5.2))', 5.2)],
        ["Ask whether selected represents an object before reading a field.",
         "C++: if (selected == nullptr) return 0; then use selected->km.",
         "The ampersand in &t takes an address; this is a different use from Trail& in a declaration."],
        "Explain why returning a pointer to a function's local Trail would be a lifetime bug in C++.",
        "Python practices explicit absence checks here, not C++ pointer arithmetic or manual memory management.",
    ),
    lesson(
        "ownership", "05 · Identity & ownership", "Give every trip an owner",
        "Create a Trail with an explicit, automatically managed lifetime.",
        ["Ownership", "RAII", "Smart pointers"],
        "A std::unique_ptr<Trail> owns one dynamically allocated Trail. When its owner "
        "goes out of scope, the Trail is destroyed automatically. std::make_unique "
        "constructs it without a handwritten new/delete pair. Ownership can be moved "
        "but not copied.\n\n"
        "Python uses automatic memory management and has no direct unique_ptr counterpart. "
        "Its companion exercise constructs independent objects rather than pretending "
        "to teach the same ownership mechanism.",
        ["Construct a Trail using the supplied name and distance.",
         "C++: return a std::make_unique<Trail>(...) result.",
         "Create a fresh object on each call."],
        "std::unique_ptr<Trail> create_trip(std::string name, double km) {\n    return nullptr;\n}",
        "def create_trip(name, km):\n    return None",
        """std::unique_ptr<Trail> create_trip(std::string name, double km) {
    return std::make_unique<Trail>(Trail{name, km, 0});
}""",
        "def create_trip(name, km):\n    return Trail(name, km)",
        [case("An object is created", 'bool(create_trip("Pond",5))', 'create_trip("Pond",5) is not None', True),
         case("Name belongs to the new object", '([]{ auto p=create_trip("Ocean",3); return p ? p->name : ""; })()',
              '(lambda p: p.name if p else "")(create_trip("Ocean",3))', "Ocean"),
         case("Distance is preserved", '([]{ auto p=create_trip("Pond",5); return p ? p->km : -1; })()',
              '(lambda p: p.km if p else -1)(create_trip("Pond",5))', 5.0)],
        ["You need to return an owning object, not the address of a local variable.",
         "std::make_unique<Trail> can be given a Trail{name, km, 0} value.",
         "Return std::make_unique<Trail>(Trail{name, km, 0});. No explicit delete is needed."],
        "C++: try copying a unique_ptr, read the compiler error, then investigate std::move. Python: prove two returned objects are independent.",
        "This companion exercise covers independent construction. For RAII and ownership transfer, use the C++ version.",
    ),
    lesson(
        "sorting", "06 · Make the tool your own", "Compare without changing the original",
        "Return distances in ascending order while preserving the caller's list.",
        ["Algorithms", "Value semantics", "Non-mutation"],
        "Sorting is already implemented by the standard library. The design question is "
        "whether sorting this view should reorder the user's original library. Here it "
        "should not.\n\n"
        "C++ receives distances by value, so it has a copy to sort. Python's sorted "
        "returns a new list; list.sort changes the existing list.",
        ["Use the standard sorting operation.", "Return the sorted collection.",
         "Keep the caller's collection unchanged."],
        "std::vector<double> shortest_first(std::vector<double> distances) {\n    return distances;\n}",
        "def shortest_first(distances):\n    return distances",
        """std::vector<double> shortest_first(std::vector<double> distances) {
    std::sort(distances.begin(), distances.end());
    return distances;
}""",
        "def shortest_first(distances):\n    return sorted(distances)",
        [case("Ascending order", "(shortest_first({5,2,3}) == std::vector<double>{2,3,5})",
              "shortest_first([5,2,3]) == [2,3,5]", True),
         case("Caller is unchanged", "([]{ std::vector<double> v{5,2}; shortest_first(v); return v[0]; })()",
              "(lambda v: (shortest_first(v),v[0])[1])([5,2])", 5),
         case("Empty collection", "shortest_first({}).empty()", "shortest_first([]) == []", True)],
        ["Avoid writing a sorting algorithm before exploring the library's tools.",
         "C++: std::sort works between begin() and end(). Python: use sorted, not list.sort.",
         "Sort the C++ parameter and return it; return sorted(distances) in Python."],
        "Sort Trail objects by distance, then by name when distances tie. Define that contract before coding.",
    ),
    lesson(
        "missing-data", "06 · Make the tool your own", "Missing is not the same as zero",
        "Average available temperatures without inventing measurements.",
        ["Optional values", "Error handling", "API contracts"],
        "Forecast data can be incomplete. A missing temperature is not a zero-degree "
        "reading. Ignore missing entries; if every reading is missing, return absence "
        "rather than a made-up average.\n\n"
        "C++ expresses a possibly absent number as std::optional<double>. Python uses "
        "None in this exercise.",
        ["Track the sum and count of present readings.",
         "Return no value if the count is zero.",
         "Otherwise return sum divided by count."],
        """std::optional<double> mean_temperature(const std::vector<std::optional<double>>& values) {
    return std::nullopt;
}""",
        "def mean_temperature(values):\n    return None",
        """std::optional<double> mean_temperature(const std::vector<std::optional<double>>& values) {
    double sum = 0; int count = 0;
    for (auto value : values) if (value) { sum += *value; ++count; }
    if (!count) return std::nullopt;
    return sum / count;
}""",
        """def mean_temperature(values):
    present = [v for v in values if v is not None]
    return sum(present) / len(present) if present else None""",
        [case("Ignore missing values", "mean_temperature({10,std::nullopt,20}).value_or(-999)",
              "(lambda x: -999 if x is None else x)(mean_temperature([10,None,20]))", 15.0),
         case("Zero is present", "mean_temperature({0,10}).value_or(-999)",
              "(lambda x: -999 if x is None else x)(mean_temperature([0,10]))", 5.0),
         case("All missing", "!mean_temperature({std::nullopt}).has_value()",
              "mean_temperature([None]) is None", True)],
        ["Keep absence distinct from a numeric value of zero.",
         "C++: if (value) checks whether an optional contains a value; *value reads it.",
         "Python: use v is not None, not if v, because zero is a valid reading."],
        "Decide how the UI should explain partially missing data. Write that message before implementing it.",
    ),
    lesson(
        "trail-graph", "07 · Independent explorer", "Find a connection through a trail network",
        "Find the fewest links between two junctions in a practice graph.",
        ["Graphs", "Breadth-first search", "Queues"],
        "A graph models junctions as nodes and trail connections as edges. links[i] lists "
        "the neighbors of junction i. Breadth-first search explores one hop at a time, "
        "which finds the fewest edges in an unweighted graph.\n\n"
        "This practice graph is not a navigable Acadia route network. Fewest links is "
        "also not necessarily shortest distance, lowest effort, or a suitable real hike.",
        ["Return -1 for invalid endpoints or an unreachable goal.",
         "Use a queue and a distance/visited collection.",
         "Mark nodes visited when enqueueing to avoid cycles."],
        "int fewest_hops(const std::vector<std::vector<int>>& links, int start, int goal) {\n    return -1;\n}",
        "def fewest_hops(links, start, goal):\n    return -1",
        """int fewest_hops(const std::vector<std::vector<int>>& links, int start, int goal) {
    int n = int(links.size());
    if (start < 0 || goal < 0 || start >= n || goal >= n) return -1;
    std::vector<int> distance(n, -1);
    std::queue<int> pending;
    distance[start] = 0; pending.push(start);
    while (!pending.empty()) {
        int node = pending.front(); pending.pop();
        if (node == goal) return distance[node];
        for (int next : links[node]) if (next >= 0 && next < n && distance[next] == -1) {
            distance[next] = distance[node] + 1; pending.push(next);
        }
    }
    return -1;
}""",
        """def fewest_hops(links, start, goal):
    if not (0 <= start < len(links) and 0 <= goal < len(links)):
        return -1
    distance = {start: 0}
    pending = deque([start])
    while pending:
        node = pending.popleft()
        if node == goal:
            return distance[node]
        for neighbor in links[node]:
            if 0 <= neighbor < len(links) and neighbor not in distance:
                distance[neighbor] = distance[node] + 1
                pending.append(neighbor)
    return -1""",
        [case("Two connections", "fewest_hops({{1},{0,2},{1}},0,2)", "fewest_hops([[1],[0,2],[1]],0,2)", 2),
         case("Already there", "fewest_hops({{}},0,0)", "fewest_hops([[]],0,0)", 0),
         case("Disconnected", "fewest_hops({{},{}},0,1)", "fewest_hops([[],[]],0,1)", -1),
         case("Empty graph", "fewest_hops({},0,0)", "fewest_hops([],0,0)", -1),
         case("Cycle terminates", "fewest_hops({{1},{0},{}},0,2)", "fewest_hops([[1],[0],[]],0,2)", -1)],
        ["Use a distance value of -1 to mean not visited. Start has distance zero.",
         "Take one node from the queue, then enqueue each unvisited neighbor with distance + 1.",
         "If the queue empties without reaching goal, return -1. The worked solution is available when you want it."],
        "Design a weighted graph where the fewest-edge route is not the shortest route. Investigate Dijkstra's algorithm.",
    ),
    lesson(
        "my-trail-finder", "07 · Independent explorer", "Put your own trail finder to work",
        "Publish your own distance filter into the real Acadia explorer.",
        ["Composition", "Contracts", "Integration"],
        "This is your first small product release. Given Trail objects and a maximum "
        "distance, return the names of matching trails sorted alphabetically. Include "
        "the boundary and preserve the caller's data.\n\n"
        "After the checks pass, this function runs against the real Acadia snapshot. "
        "You can apply its returned names in the explorer. Map length is still not an "
        "official hike mileage or a statement about suitability.",
        ["Select trails whose km is at most max_km.",
         "Collect their names, sort the names, and return them.",
         "Run the checks, then use your recommendations in the trail explorer."],
        """std::vector<std::string> recommend_trails(const std::vector<Trail>& trails, double max_km) {
    return {};
}""",
        "def recommend_trails(trails, max_km):\n    return []",
        """std::vector<std::string> recommend_trails(const std::vector<Trail>& trails, double max_km) {
    std::vector<std::string> names;
    for (const Trail& trail : trails) if (trail.km <= max_km) names.push_back(trail.name);
    std::sort(names.begin(), names.end());
    return names;
}""",
        "def recommend_trails(trails, max_km):\n    return sorted(trail.name for trail in trails if trail.km <= max_km)",
        [case("Filter and sort", '(recommend_trails({{"Pond",5},{"Ocean",3},{"Ridge",8}},5) == std::vector<std::string>{"Ocean","Pond"})',
              'recommend_trails([Trail("Pond",5),Trail("Ocean",3),Trail("Ridge",8)],5) == ["Ocean","Pond"]', True),
         case("No matches", 'recommend_trails({{"Ridge",8}},2).empty()', 'recommend_trails([Trail("Ridge",8)],2) == []', True),
         case("No mutation", '([]{ std::vector<Trail> t{{"Z",2},{"A",1}}; recommend_trails(t,5); return t[0].name; })()',
              '(lambda t: (recommend_trails(t,5),t[0].name)[1])([Trail("Z",2),Trail("A",1)])', "Z")],
        ["Combine your earlier filter with your sorting work. This time each item is a Trail.",
         "Push matching trail.name values into a separate vector/list, then sort that collection.",
         "Keep the input const in C++; use sorted over a new list or generator in Python."],
        "Choose the next feature yourself: add a user preference, support another park through GPX import, or write an elevation-noise experiment. Define a small finish line first.",
    ),
]

BY_ID = {item["id"]: item for item in LESSONS}

SANDBOX = lesson(
    "sandbox", "Open notebook", "Follow your own curiosity",
    "A separate scratch space for real C++ or Python programs. No checks. No score.",
    ["Experiment", "Standard library", "Your own ideas"],
    "Write a standalone program here. C++ needs a main function; Python runs from the "
    "top of the file. The supplied standard-library imports and Trail type are still "
    "available. Output appears in the experiment log.\n\n"
    "Programs use the same isolated runner, with no internet, no access to your journal "
    "or API key, and short time and memory limits. File experiments live only for this "
    "run. Your source draft is saved, but sandbox runs do not complete course missions.",
    ["Make a prediction before running.", "Try one small change at a time.", "Keep an interesting experiment in a backup or a field note."],
    """int main() {
    Trail trail{"My next adventure", 5.0};
    std::cout << trail.name << ": " << trail.km << " km\\n";
}""",
    """trail = Trail("My next adventure", 5.0)
print(f"{trail.name}: {trail.km} km")""",
    'int main() { std::cout << "An experiment, not an exam.\\n"; }',
    'print("An experiment, not an exam.")',
    [], ["Try printing a value, then change it.", "A short function is enough for a useful experiment.", "Ask for an explanation or work through a course mission for more structured guidance."],
    "Try a tiny program from a class or a question you have been wondering about.",
)
SANDBOX["kind"] = "sandbox"
BY_ID["sandbox"] = SANDBOX


def public_lessons():
    """Solutions are an explicit learner action, not included in initial page data."""
    result = deepcopy(LESSONS)
    for item in result:
        item.pop("solution")
        for test in item["cases"]:
            test.pop("cpp")
            test.pop("python")
    return result
