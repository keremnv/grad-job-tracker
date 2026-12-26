import java.io.*;
import org.apache.uima.UIMAFramework;
import org.apache.uima.util.*;
import org.apache.uima.cas.*;
class RoundTrip {
    public static void main(String[] args) throws Exception {
        var types = UIMAFramework.getXMLParser().parseTypeSystemDescription(
            new XMLInputSource("types.xml"));
        CAS cas = CasCreationUtils.createCas(types, null, null);
        var block = cas.getTypeSystem().getType("gjw.SourceBlock");
        var heading = block.getFeatureByBaseName("heading");
        for (String name : args) {
            cas.reset();
            try (var in = new FileInputStream(name)) {
                CasIOUtils.load(in, cas);
            }
            int count = 0;
            for (var b : cas.getAnnotationIndex(block)) {
                b.getCoveredText();
                if (b.getFeatureValue(heading) != null) count++;
            }
            System.out.println(name + " heading links " + count);
            try (var out = new FileOutputStream("java-" + name)) {
                CasIOUtils.save(cas, out, SerialFormat.XMI);
            }
        }
    }
}
