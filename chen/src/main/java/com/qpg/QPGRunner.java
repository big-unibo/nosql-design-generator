// Modified for the paper artifact. Run one workload without changing its input file.
package com.qpg;

import com.qpg.core.QPGGenerator;
import com.qpg.model.QPGInput;
import com.qpg.model.common.Keyword;
import com.qpg.parser.QPGWorkloadParser;

import java.nio.file.Paths;

public final class QPGRunner {
    public static QPGInput input;
    public static char nosql_type;

    private QPGRunner() { }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Expected input .info, output .json and case name");
        }
        nosql_type = Keyword.TARGET_NOSQL_TYPE_DOC;
        input = QPGWorkloadParser.run(args[0]);
        QPGGenerator generator = new QPGGenerator();
        generator.init();
        ChenSchemaExporter.write(Paths.get(args[1]), args[2], generator.optimize());
    }
}
