package hub;

public class Fault extends RuntimeException {
    final int status;
    public Fault(int status, String message) { super(message); this.status = status; }
    public static void check(boolean ok, String message) { if (!ok) throw new Fault(400, message); }
    public static String required(String value, int max) {
        check(value != null && !value.isBlank() && value.length() <= max, "请填写必填内容，最多 " + max + " 字");
        return value.strip();
    }
}
