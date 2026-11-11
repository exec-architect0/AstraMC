gradle.projectsEvaluated {
    gradle.taskGraph.whenReady {
        allTasks.forEach { t ->
            if (t.javaClass.simpleName.contains("CheckoutRepo")) {
                t.doLast {
                    val up = java.io.File("/home/z/my-project/server-fork/Folia/.gradle/caches/paperweight/upstreams/paper/paper-server/patches")
                    val snap = java.io.File("/home/z/my-project/logs/d10-work/fresh-patches-snapshot.tar.gz")
                    if (up.exists() && !snap.exists()) {
                        val pb = ProcessBuilder("tar", "czf", snap.absolutePath, "-C", up.absolutePath, ".")
                        pb.inheritIO().start().waitFor()
                        println("UP-SNAPSHOT: upstream patch sets archived to " + snap.absolutePath)
                    }
                    listOf("sources", "features").forEach { sub ->
                        val d = java.io.File(up, sub)
                        if (d.exists()) d.deleteRecursively()
                        d.mkdirs()
                    }
                    val fp = java.io.File("/home/z/my-project/server-fork/Folia/folia-server/minecraft-patches")
                    listOf("sources", "resources", "features").forEach { sub ->
                        val d = java.io.File(fp, sub)
                        if (d.exists()) d.deleteRecursively()
                        d.mkdirs()
                    }
                    println("UP-NEUTRALIZE: emptied upstream + folia-server patch sets after checkout")
                }
            }
        }
    }
}
