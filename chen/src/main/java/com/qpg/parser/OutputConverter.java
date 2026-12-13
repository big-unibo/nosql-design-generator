package com.qpg.parser;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

public class OutputConverter {

    static class Collection {
        private String name;
        private List<Collection> embeds;
        private List<String> flats;

        public Collection(String name) {
            this.name = name;
            this.embeds = new ArrayList<>();
            this.flats = new ArrayList<>();
        }

        public void addEmbed(Collection embed) {
            this.embeds.add(embed);
        }

        public void addFlat(String flat) {
            this.flats.add(flat);
        }

        private String strInternal() {
            StringBuilder result = new StringBuilder();
            for (Collection embed : embeds) {
                result.append(" ").append(name.substring(0, 1).toUpperCase()).append(name.substring(1)).append("_[EMBED]_").append(embed.name.substring(0, 1).toUpperCase()).append(embed.name.substring(1));
                result.append(embed.strInternal());
            }
            for (String flat : flats) {
                result.append(" ").append(name.substring(0, 1).toUpperCase()).append(name.substring(1)).append("_[FLAT]_").append(flat.substring(0, 1).toUpperCase()).append(flat.substring(1));
            }
            return result.toString();
        }

        @Override
        public String toString() {
            StringBuilder result = new StringBuilder(name.toUpperCase());
            result.append(this.strInternal());
            return result.toString();
        }
    }

    private static List<Collection> parseAllCollections(String inputText) {
        List<Collection> resultCollections = new ArrayList<>();
        Pattern pattern = Pattern.compile("Collection:(\\w+)\\{(.*?)\\}\\s*keys:\\{(.*?)\\}", Pattern.DOTALL);
        Matcher matcher = pattern.matcher(inputText);

        while (matcher.find()) {
            String name = matcher.group(1);
            String fields = matcher.group(2);
            Collection collectionObj = parseCollection(name, fields);
            resultCollections.add(collectionObj);
        }

        return resultCollections;
    }

    private static Collection parseCollection(String name, String fields) {
        Collection collectionObj = new Collection(name);

        Pattern subCollectionPattern = Pattern.compile("(\\w+):\\{(.*)\\}", Pattern.DOTALL);
        Matcher subCollectionMatcher = subCollectionPattern.matcher(fields);

        ArrayList<String[]> subCollections = new ArrayList<>();
        while (subCollectionMatcher.find()) {
            subCollections.add(new String[]{subCollectionMatcher.group(1), subCollectionMatcher.group(2)});
        }

        fields = fields.replaceAll("(\\w+):\\{(.*)\\}", "");

        String[] flatFields = fields.split(";");
        ArrayList<String> flatFieldsList = new ArrayList<>();
        for (String f : flatFields) {
            if (f.contains(":") && !subCollections.contains(new String[]{f.split(":")[0], ""})) {
                flatFieldsList.add(f.split(":")[0]);
            }
        }

        HashMap<String, Integer> radiciCounter = new HashMap<>();
        for (String elem : flatFieldsList) {
            String radice = elem.replace("\n", "").split("_")[0];
            radiciCounter.put(radice, radiciCounter.getOrDefault(radice, 0) + 1);
        }

        for (String radice : radiciCounter.keySet()) {
            int count = radiciCounter.get(radice);
            if (!radice.equals(name) && !radice.equals("CreditCard") && !radice.equals("Bill") && count > 1) {
                collectionObj.addFlat(radice);
            }
        }

        for (String[] subCollection : subCollections) {
            String subName = subCollection[0];
            String subFields = subCollection[1];
            Collection embedColl = parseCollection(subName, subFields);
            collectionObj.addEmbed(embedColl);
        }

        return collectionObj;
    }

    private static String collectionsToString(List<Collection> collections) {
        Collections.sort(collections, (c1, c2) -> c1.toString().compareTo(c2.toString()));
        return collections.stream().map(Collection::toString).collect(Collectors.joining(" "));
    }



    public static String convert(String inputText, Boolean printOutputToConsole) {
        List<Collection> collections = parseAllCollections(inputText);
        String output = collectionsToString(collections);

        System.out.println("*** CHEN: " + output);
        if(printOutputToConsole) {
            System.out.println(inputText);
        }

        return output;
    }

}
