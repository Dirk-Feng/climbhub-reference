package hub;

/** Same short label for platform input, historical rows and indexed public lookups. */
final class City {
    private City() {}
    static String canonical(String input) {
        String name=Fault.required(input,40);
        // Keep names such as 沙市. Do not remove occurrences inside the name.
        if (name.length()>2 && name.endsWith("市")) name=name.substring(0,name.length()-1).stripTrailing();
        Fault.check(!name.equals("市") && !(name.length()>2 && name.endsWith("市")),"请填写有效城市名称");
        return name;
    }
}
