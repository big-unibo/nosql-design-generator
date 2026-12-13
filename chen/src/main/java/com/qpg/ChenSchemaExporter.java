package com.qpg;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.qpg.core.QPGGenerator;
import com.qpg.model.qpg.QPGEdge;
import com.qpg.model.qpg.QPGNode;
import com.qpg.model.uml.UMLAttribute;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Exports aggregation trees before the document printer flattens to-one edges. */
public final class ChenSchemaExporter {
    private ChenSchemaExporter() { }

    public static void write(Path output, String caseStudy, List<List<String>> groups) throws IOException {
        List<Map<String, Object>> collections = new ArrayList<>();
        for (List<String> group : groups) {
            if (group.isEmpty()) {
                throw new IllegalArgumentException("Empty Chen aggregation group");
            }
            QPGNode root = QPGGenerator.agg_ap.get(group.get(0));
            Set<QPGNode> ancestors = Collections.newSetFromMap(new IdentityHashMap<QPGNode, Boolean>());
            collections.add(tree(root, group, ancestors));
        }
        if (collections.isEmpty()) {
            throw new IllegalArgumentException("Chen returned no collections");
        }
        Map<String, Object> schema = new LinkedHashMap<>();
        schema.put("format_version", 1);
        schema.put("technique", "chen");
        schema.put("case_study", caseStudy);
        schema.put("collections", collections);
        Path absoluteOutput = output.toAbsolutePath();
        Files.createDirectories(absoluteOutput.getParent());
        new ObjectMapper().writerWithDefaultPrettyPrinter().writeValue(absoluteOutput.toFile(), schema);
    }

    private static Map<String, Object> tree(QPGNode node, List<String> labels, Set<QPGNode> ancestors) {
        if (node == null || !ancestors.add(node)) {
            throw new IllegalArgumentException("Missing root or cycle in Chen collection tree");
        }
        List<String> nodeLabels = new ArrayList<>();
        for (String label : labels) {
            if (node.involvedInAgg(label)) {
                nodeLabels.add(label);
            }
        }
        List<Map<String, Object>> edges = new ArrayList<>();
        for (QPGEdge edge : node.getOutEdges()) {
            // Follow the same label propagation as DocModel.mapNode.
            if (edge.isInAgg(labels)) {
                QPGNode childNode = edge.getEndNode();
                Map<String, Object> childTree = tree(childNode, nodeLabels, ancestors);
                // A to-one leaf holding only its key is a reference, not embedded data.
                if (edge.getCard(childNode) == 1 && ((List<?>) childTree.get("edges")).isEmpty()
                        && !hasNonKeyAttributes(childNode, nodeLabels)) {
                    continue;
                }
                Map<String, Object> child = new LinkedHashMap<>();
                child.put("relationship", edge.getRelName());
                child.put("to", childTree);
                edges.add(child);
            }
        }
        ancestors.remove(node);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("entity", node.getUmlClass().getName());
        result.put("edges", edges);
        return result;
    }

    private static boolean hasNonKeyAttributes(QPGNode node, List<String> labels) {
        for (String label : labels) {
            List<UMLAttribute> attributes = new ArrayList<>();
            attributes.addAll(node.getEAattrs(label));
            attributes.addAll(node.getIAattrs(label));
            attributes.addAll(node.getOAattrs(label));
            attributes.addAll(node.getPAattrs(label));
            for (UMLAttribute attribute : attributes) {
                if (!attribute.isPrimaryKey()) {
                    return true;
                }
            }
        }
        return false;
    }
}
